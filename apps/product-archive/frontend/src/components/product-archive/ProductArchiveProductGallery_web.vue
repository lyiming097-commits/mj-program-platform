<script setup>
import { computed } from "vue";
import { Eye, Image as ImageIcon, Loader2, Plus, Upload, X } from "@lucide/vue";
import { PRODUCT_MATERIAL_MISSING_TEXT } from "./productMaterialDisplay.js";

const props = defineProps({
  product: { type: Object, default: () => ({}) },
  editable: { type: Boolean, default: false },
  uploading: { type: Boolean, default: false },
});

const emit = defineEmits(["upload", "remove", "preview"]);
function galleryImage(source, thumbnail, preview, label, slot) {
  const originalUrl = String(source || "").trim();
  const thumbnailUrl = String(thumbnail || "").trim();
  const previewUrl = String(preview || "").trim();
  const isLocalDraft = originalUrl.startsWith("data:image/") || originalUrl.startsWith("blob:");
  return {
    source: originalUrl,
    // Persisted images must use a server-rendered derivative. Only a new
    // unsaved browser draft may use its local data/blob URL temporarily.
    thumb: thumbnailUrl || (isLocalDraft ? originalUrl : ""),
    preview: previewUrl || thumbnailUrl || (isLocalDraft ? originalUrl : ""),
    label,
    slot,
  };
}

const coverImage = computed(() => galleryImage(
  props.product?.imageData,
  props.product?.imageThumb,
  props.product?.imagePreview,
  "封面图片",
  "cover",
));
const detailImages = computed(() => Array.from({ length: 4 }, (_, index) => galleryImage(
  props.product?.detailImages?.[index],
  props.product?.detailImageThumbs?.[index],
  props.product?.detailImagePreviews?.[index],
  `细节图片${index + 1}`,
  `detail-${index + 1}`,
)));
const otherImages = computed(() => {
  const sources = Array.isArray(props.product?.otherImages) ? props.product.otherImages : [];
  return sources
    .map((source, index) => galleryImage(
      source,
      props.product?.otherImageThumbs?.[index],
      props.product?.otherImagePreviews?.[index],
      `其他图片${index + 1}`,
      `other-${index + 1}`,
    ))
    .filter(image => image.source);
});
const previewImages = computed(() => [
  ...(coverImage.value.source ? [coverImage.value] : []),
  ...detailImages.value.filter(image => image.source),
  ...otherImages.value,
]);

function chooseFiles(event, target, index = -1) {
  const files = [...(event.target?.files || [])];
  if (event.target) event.target.value = "";
  if (files.length) emit("upload", { files, target, index });
}

function openPreview(image, group = "") {
  if (!image?.source || !image?.preview) return;
  const images = group === "other" ? otherImages.value : previewImages.value;
  emit("preview", {
    url: image.preview,
    thumb: image.thumb,
    label: image.label,
    productId: String(props.product?.id || "").trim(),
    images: images.map(item => ({
      url: item.preview,
      thumb: item.thumb || item.preview,
      label: item.label,
      slot: item.slot,
    })),
  });
}
</script>

<template>
  <div v-if="!editable" class="product-gallery-readonly">
    <button
      v-if="coverImage.source && coverImage.thumb"
      type="button"
      class="product-gallery-readonly-cover"
      title="查看封面图片"
      @click="openPreview(coverImage)"
    >
      <img :src="coverImage.thumb" alt="封面图片" loading="lazy" decoding="async" />
      <span class="product-gallery-preview-mask"><Eye class="h-4 w-4" />查看大图</span>
    </button>
    <div v-else class="product-gallery-readonly-cover is-empty">
      <ImageIcon class="h-8 w-8" />
      <span>{{ coverImage.source ? '图片处理中' : PRODUCT_MATERIAL_MISSING_TEXT }}</span>
    </div>

    <div class="product-gallery-readonly-thumbnails">
      <template v-for="(image, index) in detailImages" :key="`readonly-detail-${index}`">
        <button
          v-if="image.source && image.thumb"
          type="button"
          class="product-gallery-readonly-thumbnail"
          :title="`查看${image.label}`"
          @click="openPreview(image)"
        >
          <img :src="image.thumb" :alt="image.label" loading="lazy" decoding="async" />
        </button>
        <div v-else class="product-gallery-readonly-thumbnail is-empty"><span>{{ image.source ? '图片处理中' : PRODUCT_MATERIAL_MISSING_TEXT }}</span></div>
      </template>
      <button
        v-if="otherImages.length && otherImages[0].thumb"
        type="button"
        class="product-gallery-readonly-thumbnail product-gallery-readonly-more"
        :title="`查看其他图片，共${otherImages.length}张`"
        @click="openPreview(otherImages[0], 'other')"
      >
        <img :src="otherImages[0].thumb" alt="其他图片" loading="lazy" decoding="async" />
        <span>+{{ otherImages.length }}</span>
      </button>
      <div v-else class="product-gallery-readonly-thumbnail is-empty"><span>{{ otherImages.length ? '图片处理中' : PRODUCT_MATERIAL_MISSING_TEXT }}</span></div>
    </div>
  </div>

  <div v-else class="product-gallery-layout">
    <article class="product-gallery-cover">
      <div class="product-gallery-label-row">
        <div>
          <span class="product-gallery-label">封面图片</span>
          <span class="product-gallery-hint">产品列表默认使用</span>
        </div>
        <div v-if="editable && coverImage.source" class="product-gallery-actions">
          <label class="product-gallery-icon-action" title="替换封面图片">
            <Upload class="h-3.5 w-3.5" />
            <input type="file" accept="image/*" class="sr-only" :disabled="uploading" @change="chooseFiles($event, 'cover')" />
          </label>
          <button type="button" class="product-gallery-icon-action is-danger" title="删除封面图片" :disabled="uploading" @click="$emit('remove', { target: 'cover', index: -1, url: coverImage.source })"><X class="h-3.5 w-3.5" /></button>
        </div>
      </div>
      <button v-if="coverImage.source && coverImage.thumb" type="button" class="product-gallery-image product-gallery-image-cover group" @click="openPreview(coverImage)">
        <img :src="coverImage.thumb" alt="封面图片" loading="lazy" decoding="async" />
        <span class="product-gallery-preview-mask"><Eye class="h-4 w-4" />查看大图</span>
      </button>
      <label v-else-if="editable" class="product-gallery-empty product-gallery-image-cover" :class="uploading ? 'is-disabled' : ''">
        <Loader2 v-if="uploading" class="h-6 w-6 animate-spin" />
        <ImageIcon v-else class="h-7 w-7" />
        <span>{{ uploading ? '正在上传' : '上传封面图片' }}</span>
        <input type="file" accept="image/*" class="sr-only" :disabled="uploading" @change="chooseFiles($event, 'cover')" />
      </label>
      <div v-else class="product-gallery-empty product-gallery-image-cover"><ImageIcon class="h-7 w-7" /><span>暂无封面图片</span></div>
    </article>

    <div class="product-gallery-detail-grid">
      <article v-for="(image, index) in detailImages" :key="`detail-image-${index}`" class="product-gallery-detail-card">
        <div class="product-gallery-label-row">
          <span class="product-gallery-label">{{ image.label }}</span>
          <div v-if="editable && image.source" class="product-gallery-actions">
            <label class="product-gallery-icon-action" :title="`替换细节图片${index + 1}`">
              <Upload class="h-3.5 w-3.5" />
              <input type="file" accept="image/*" class="sr-only" :disabled="uploading" @change="chooseFiles($event, 'detail', index)" />
            </label>
            <button type="button" class="product-gallery-icon-action is-danger" :title="`删除${image.label}`" :disabled="uploading" @click="$emit('remove', { target: 'detail', index, url: image.source })"><X class="h-3.5 w-3.5" /></button>
          </div>
        </div>
        <button v-if="image.source && image.thumb" type="button" class="product-gallery-image product-gallery-image-detail group" @click="openPreview(image)">
          <img :src="image.thumb" :alt="image.label" loading="lazy" decoding="async" />
          <span class="product-gallery-preview-mask"><Eye class="h-4 w-4" />查看大图</span>
        </button>
        <label v-else-if="editable" class="product-gallery-empty product-gallery-image-detail" :class="uploading ? 'is-disabled' : ''">
          <Plus class="h-5 w-5" /><span>添加图片</span>
          <input type="file" accept="image/*" class="sr-only" :disabled="uploading" @change="chooseFiles($event, 'detail', index)" />
        </label>
        <div v-else class="product-gallery-empty product-gallery-image-detail"><ImageIcon class="h-5 w-5" /><span>暂无图片</span></div>
      </article>
    </div>

    <section class="product-gallery-other">
      <div class="product-gallery-other-head">
        <div>
          <span class="product-gallery-label">其他图片</span>
          <span class="product-gallery-hint">{{ otherImages.length }} 张</span>
        </div>
        <label v-if="editable" class="product-gallery-add-button" :class="uploading ? 'is-disabled' : ''">
          <Loader2 v-if="uploading" class="h-3.5 w-3.5 animate-spin" /><Plus v-else class="h-3.5 w-3.5" />添加图片
          <input type="file" accept="image/*" multiple class="sr-only" :disabled="uploading" @change="chooseFiles($event, 'other')" />
        </label>
      </div>
      <div v-if="otherImages.length" class="product-gallery-other-grid">
        <article v-for="(image, index) in otherImages" :key="`${image.source}-${index}`" class="product-gallery-other-card">
          <button v-if="image.thumb" type="button" class="product-gallery-image product-gallery-image-other group" @click="openPreview(image, 'other')">
            <img :src="image.thumb" :alt="image.label" loading="lazy" decoding="async" />
            <span class="product-gallery-preview-mask"><Eye class="h-4 w-4" />查看</span>
          </button>
          <div v-else class="product-gallery-empty product-gallery-image-other"><ImageIcon class="h-5 w-5" /><span>图片处理中</span></div>
          <button v-if="editable" type="button" class="product-gallery-remove-other" title="删除图片" :disabled="uploading" @click="$emit('remove', { target: 'other', index, url: image.source })"><X class="h-3.5 w-3.5" /></button>
          <span class="product-gallery-other-index">{{ index + 1 }}</span>
        </article>
      </div>
      <label v-else-if="editable" class="product-gallery-other-empty" :class="uploading ? 'is-disabled' : ''">
        <Plus class="h-5 w-5" /><span>添加其他图片，可一次选择多张</span>
        <input type="file" accept="image/*" multiple class="sr-only" :disabled="uploading" @change="chooseFiles($event, 'other')" />
      </label>
      <div v-else class="product-gallery-other-empty"><ImageIcon class="h-5 w-5" /><span>暂无其他图片</span></div>
    </section>
  </div>
</template>

<style scoped>
.product-gallery-layout { display: grid; grid-template-columns: minmax(280px, 1.15fr) minmax(420px, 1.85fr); gap: 16px; }
.product-gallery-readonly { width: 100%; min-width: 0; }
.product-gallery-readonly-cover { position: relative; display: flex; width: 100%; aspect-ratio: 4 / 3; min-height: 180px; max-height: 300px; overflow: hidden; align-items: center; justify-content: center; border: 1px solid #e2e8f0; border-radius: 7px; background: #f8fafc; cursor: zoom-in; }
.product-gallery-readonly-cover img, .product-gallery-readonly-thumbnail img { width: 100%; height: 100%; object-fit: contain; }
.product-gallery-readonly-cover.is-empty, .product-gallery-readonly-thumbnail.is-empty { flex-direction: column; gap: 8px; background: #f1f5f9; color: #94a3b8; cursor: default; font-size: 12px; font-weight: 700; }
.product-gallery-readonly-thumbnails { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; margin-top: 10px; }
.product-gallery-readonly-thumbnail { position: relative; display: flex; width: 100%; aspect-ratio: 4 / 3; min-width: 0; overflow: hidden; align-items: center; justify-content: center; border: 1px solid #e2e8f0; border-radius: 6px; background: #f8fafc; cursor: zoom-in; transition: border-color 120ms ease, box-shadow 120ms ease; }
.product-gallery-readonly-thumbnail:not(.is-empty):hover { border-color: #93c5fd; box-shadow: 0 0 0 2px rgba(59, 130, 246, .1); }
.product-gallery-readonly-more::after { position: absolute; inset: 0; content: ""; background: rgba(15, 23, 42, .5); }
.product-gallery-readonly-more span { position: absolute; z-index: 1; color: white; font-size: 22px; font-weight: 800; line-height: 1; }
.product-gallery-cover, .product-gallery-detail-card, .product-gallery-other { min-width: 0; }
.product-gallery-label-row, .product-gallery-other-head { display: flex; min-height: 28px; align-items: center; justify-content: space-between; gap: 8px; }
.product-gallery-label { color: #334155; font-size: 13px; font-weight: 700; }
.product-gallery-hint { margin-left: 8px; color: #94a3b8; font-size: 11px; font-weight: 600; }
.product-gallery-actions { display: flex; align-items: center; gap: 4px; }
.product-gallery-icon-action { display: inline-flex; width: 26px; height: 26px; cursor: pointer; align-items: center; justify-content: center; border: 1px solid #bfdbfe; border-radius: 6px; background: #eff6ff; color: #2563eb; transition: 120ms ease; }
.product-gallery-icon-action:hover { border-color: #93c5fd; background: #dbeafe; }
.product-gallery-icon-action.is-danger { border-color: #fecaca; background: #fef2f2; color: #dc2626; }
.product-gallery-image, .product-gallery-empty { position: relative; display: flex; width: 100%; overflow: hidden; align-items: center; justify-content: center; border: 1px solid #e2e8f0; border-radius: 7px; background: #f8fafc; }
.product-gallery-image { cursor: zoom-in; }
.product-gallery-image img { width: 100%; height: 100%; object-fit: contain; }
.product-gallery-image-cover { height: 300px; }
.product-gallery-image-detail { height: 132px; }
.product-gallery-image-other { height: 112px; }
.product-gallery-empty { flex-direction: column; gap: 7px; border-style: dashed; color: #94a3b8; font-size: 12px; font-weight: 700; }
label.product-gallery-empty { cursor: pointer; }
label.product-gallery-empty:hover, .product-gallery-other-empty:hover { border-color: #93c5fd; background: #eff6ff; color: #2563eb; }
.is-disabled { cursor: not-allowed !important; opacity: .55; }
.product-gallery-preview-mask { position: absolute; inset: auto 8px 8px auto; display: inline-flex; align-items: center; gap: 5px; border-radius: 5px; background: rgba(15, 23, 42, .78); padding: 5px 8px; color: white; font-size: 11px; font-weight: 700; opacity: 0; transition: opacity 120ms ease; }
.product-gallery-image:hover .product-gallery-preview-mask, .product-gallery-readonly-cover:hover .product-gallery-preview-mask { opacity: 1; }
.product-gallery-detail-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.product-gallery-other { grid-column: 1 / -1; border-top: 1px solid #e2e8f0; padding-top: 14px; }
.product-gallery-add-button { display: inline-flex; height: 30px; cursor: pointer; align-items: center; gap: 6px; border-radius: 6px; background: #2563eb; padding: 0 11px; color: white; font-size: 12px; font-weight: 700; }
.product-gallery-other-grid { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 10px; margin-top: 10px; }
.product-gallery-other-card { position: relative; min-width: 0; }
.product-gallery-remove-other { position: absolute; top: 6px; right: 6px; display: flex; width: 25px; height: 25px; align-items: center; justify-content: center; border-radius: 5px; background: rgba(220, 38, 38, .9); color: white; }
.product-gallery-other-index { position: absolute; bottom: 6px; left: 6px; border-radius: 4px; background: rgba(15, 23, 42, .72); padding: 2px 6px; color: white; font-size: 10px; font-weight: 700; }
.product-gallery-other-empty { display: flex; height: 92px; cursor: pointer; align-items: center; justify-content: center; gap: 8px; margin-top: 10px; border: 1px dashed #cbd5e1; border-radius: 7px; background: #f8fafc; color: #94a3b8; font-size: 12px; font-weight: 700; }
@media (max-width: 900px) { .product-gallery-layout { grid-template-columns: 1fr; } .product-gallery-other { grid-column: auto; } .product-gallery-other-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } .product-gallery-readonly-thumbnails { gap: 6px; } }
</style>
