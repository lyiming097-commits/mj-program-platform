<script setup>
import { computed } from "vue";
import { Eye, Image as ImageIcon, Loader2, Upload, X } from "@lucide/vue";
import { PRODUCT_MATERIAL_MISSING_TEXT } from "./productMaterialDisplay.js";

const props = defineProps({
  product: { type: Object, default: () => ({}) },
  editable: { type: Boolean, default: false },
  uploading: { type: Boolean, default: false },
});

const emit = defineEmits(["upload", "remove", "preview"]);

const image = computed(() => {
  const source = String(props.product?.sizeImage || "").trim();
  const thumbnail = String(props.product?.sizeImageThumb || "").trim();
  const preview = String(props.product?.sizeImagePreview || "").trim();
  const isLocalDraft = source.startsWith("data:image/") || source.startsWith("blob:");
  return {
    source,
    thumb: thumbnail || (isLocalDraft ? source : ""),
    preview: preview || thumbnail || (isLocalDraft ? source : ""),
  };
});

function chooseFile(event) {
  const files = [...(event.target?.files || [])].slice(0, 1);
  if (event.target) event.target.value = "";
  if (files.length) emit("upload", { files, target: "size", index: -1 });
}

function openPreview() {
  if (!image.value.source || !image.value.preview) return;
  emit("preview", {
    url: image.value.preview,
    thumb: image.value.thumb,
    label: "尺寸图",
    productId: String(props.product?.id || "").trim(),
    images: [{
      url: image.value.preview,
      thumb: image.value.thumb || image.value.preview,
      label: "尺寸图",
      slot: "size",
    }],
  });
}
</script>

<template>
  <div class="product-size-image">
    <div class="product-size-image-head">
      <span>尺寸图</span>
      <div v-if="editable && image.source" class="product-size-image-actions">
        <label class="product-size-image-action" title="替换尺寸图">
          <Upload class="h-3.5 w-3.5" />
          <input type="file" accept="image/*" class="sr-only" :disabled="uploading" @change="chooseFile" />
        </label>
        <button
          type="button"
          class="product-size-image-action is-danger"
          title="删除尺寸图"
          :disabled="uploading"
          @click="$emit('remove', { target: 'size', index: -1, url: image.source })"
        >
          <X class="h-3.5 w-3.5" />
        </button>
      </div>
    </div>

    <button
      v-if="image.source && image.thumb"
      type="button"
      class="product-size-image-frame has-image group"
      title="查看尺寸图"
      @click="openPreview"
    >
      <img :src="image.thumb" alt="尺寸图" loading="lazy" decoding="async" />
      <span class="product-size-image-preview"><Eye class="h-4 w-4" />查看大图</span>
    </button>
    <label v-else-if="editable" class="product-size-image-frame is-empty" :class="{ 'is-disabled': uploading }">
      <Loader2 v-if="uploading" class="h-6 w-6 animate-spin" />
      <ImageIcon v-else class="h-7 w-7" />
      <span>{{ uploading ? '正在上传' : '上传尺寸图' }}</span>
      <input type="file" accept="image/*" class="sr-only" :disabled="uploading" @change="chooseFile" />
    </label>
    <div v-else class="product-size-image-frame is-empty">
      <ImageIcon class="h-7 w-7" />
      <span>{{ image.source ? '图片处理中' : PRODUCT_MATERIAL_MISSING_TEXT }}</span>
    </div>
  </div>
</template>

<style scoped>
.product-size-image {
  display: grid;
  min-width: 0;
  min-height: 190px;
  grid-template-rows: 28px minmax(0, 1fr);
}

.product-size-image-head {
  display: flex;
  min-width: 0;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  color: #334155;
  font-size: 13px;
  font-weight: 700;
}

.product-size-image-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}

.product-size-image-action {
  display: inline-flex;
  width: 26px;
  height: 24px;
  cursor: pointer;
  align-items: center;
  justify-content: center;
  border: 1px solid #bfdbfe;
  border-radius: 6px;
  background: #eff6ff;
  color: #2563eb;
  transition: border-color 120ms ease, background-color 120ms ease;
}

.product-size-image-action:hover {
  border-color: #93c5fd;
  background: #dbeafe;
}

.product-size-image-action.is-danger {
  border-color: #fecaca;
  background: #fef2f2;
  color: #dc2626;
}

.product-size-image-frame {
  position: relative;
  display: flex;
  width: 100%;
  min-height: 162px;
  overflow: hidden;
  align-items: center;
  justify-content: center;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
  background: #f8fafc;
}

.product-size-image-frame.has-image {
  cursor: zoom-in;
}

.product-size-image-frame img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.product-size-image-frame.is-empty {
  flex-direction: column;
  gap: 7px;
  border-style: dashed;
  color: #94a3b8;
  font-size: 12px;
  font-weight: 700;
}

label.product-size-image-frame.is-empty {
  cursor: pointer;
}

label.product-size-image-frame.is-empty:hover {
  border-color: #93c5fd;
  background: #eff6ff;
  color: #2563eb;
}

.product-size-image-preview {
  position: absolute;
  right: 8px;
  bottom: 8px;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border-radius: 5px;
  background: rgba(15, 23, 42, 0.78);
  padding: 5px 8px;
  color: #ffffff;
  font-size: 11px;
  font-weight: 700;
  opacity: 0;
  transition: opacity 120ms ease;
}

.product-size-image-frame:hover .product-size-image-preview {
  opacity: 1;
}

.is-disabled {
  cursor: not-allowed !important;
  opacity: 0.55;
}
</style>
