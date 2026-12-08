<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { ChevronLeft, ChevronRight, Package, X } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";

import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";
import { useSharedProductCatalog } from "@/data/useSharedProductCatalog";
import { projectProductCard, projectProductKey, projectProducts } from "./project-products.js";
import {
  PROJECT_CARD_GALLERY_MAX_VISIBLE,
  PROJECT_CARD_GALLERY_FIXED_MORE_WIDTH,
  PROJECT_CARD_GALLERY_SLOT_WIDTH,
  projectCardGalleryVisibleCount,
} from "./project-card-gallery.js";

const props = defineProps({
  project: { type: Object, required: true },
  fixedSlots: { type: Boolean, default: false },
});

const productCatalog = useSharedProductCatalog();
const galleryRoot = ref(null);
const failedThumbnails = ref(new Set());
const visibleProductCount = ref(null);
const previewOpen = ref(false);
const previewIndex = ref(0);
const previewDialog = ref(null);
const triggerElement = ref(null);
let previousBodyOverflow = "";
let bodyLocked = false;
let galleryObserver = null;
let windowResizeFallback = false;

function archiveImageUrl(productArchiveId, variant) {
  const id = Number(productArchiveId);
  return Number.isInteger(id) && id > 0
    ? `/api/product-archive/products/${id}/image/?slot=cover&variant=${variant}`
    : "";
}

const products = computed(() => projectProducts(props.project).map((product) => {
  const card = projectProductCard(product, productCatalog.items.value, productCatalog.loaded.value);
  const custom = product.productSource === "custom";
  const thumbnailUrl = custom
    ? card.coverThumbnailUrl || ""
    : archiveImageUrl(product.productArchiveId, "thumbnail");
  const previewUrl = custom
    ? card.coverPreviewUrl || thumbnailUrl
    : archiveImageUrl(product.productArchiveId, "preview");
  return {
    key: projectProductKey(product),
    card,
    name: card.abbr || card.name || product.product || "未命名产品",
    hasCover: card.hasCoverImage === true && Boolean(thumbnailUrl || previewUrl),
    thumbnailUrl,
    previewUrl,
  };
}));
const displayedProductCount = computed(() => props.fixedSlots
  ? projectCardGalleryVisibleCount(PROJECT_CARD_GALLERY_SLOT_WIDTH, products.value.length, PROJECT_CARD_GALLERY_FIXED_MORE_WIDTH)
  : visibleProductCount.value ?? Math.min(products.value.length, PROJECT_CARD_GALLERY_MAX_VISIBLE));
const galleryStyle = computed(() => props.fixedSlots
  ? { "--pd-project-gallery-slot-width": `${PROJECT_CARD_GALLERY_SLOT_WIDTH}px` }
  : undefined);
const visibleProducts = computed(() => products.value.slice(0, displayedProductCount.value));
const hiddenProducts = computed(() => products.value.slice(displayedProductCount.value));
const previewProducts = computed(() => products.value);
const currentPreview = computed(() => previewProducts.value[previewIndex.value] || null);
const currentPreviewFailed = ref(false);

watch(() => props.project.id, () => {
  failedThumbnails.value = new Set();
  visibleProductCount.value = null;
  closePreview(false);
});

function syncVisibleProductCount(width = galleryRoot.value?.getBoundingClientRect().width) {
  if (props.fixedSlots) return;
  const measuredWidth = Number(width);
  if (!Number.isFinite(measuredWidth) || measuredWidth <= 0) return;
  visibleProductCount.value = projectCardGalleryVisibleCount(measuredWidth, products.value.length);
}

function handleWindowResize() {
  syncVisibleProductCount();
}

watch(galleryRoot, (element, previousElement) => {
  if (previousElement) galleryObserver?.unobserve(previousElement);
  if (!element) return;
  galleryObserver?.observe(element);
  nextTick(() => syncVisibleProductCount());
}, { flush: "post" });

watch(products, () => {
  nextTick(() => syncVisibleProductCount());
}, { flush: "post" });

function thumbnailFailed(key) {
  failedThumbnails.value = new Set(failedThumbnails.value).add(key);
}

function openPreview(product) {
  const index = previewProducts.value.findIndex((item) => item.key === product.key);
  if (index < 0) return;
  triggerElement.value = document.activeElement;
  previewIndex.value = index;
  currentPreviewFailed.value = false;
  previewOpen.value = true;
}

function closePreview(restoreFocus = true) {
  previewOpen.value = false;
  if (!restoreFocus) triggerElement.value = null;
}

function stepPreview(delta) {
  const length = previewProducts.value.length;
  if (!length) return;
  previewIndex.value = (previewIndex.value + delta + length) % length;
  currentPreviewFailed.value = false;
}

function focusables() {
  return [...(previewDialog.value?.querySelectorAll(
    'button:not(:disabled), [href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])',
  ) || [])].filter((element) => element.getClientRects().length);
}

function handleKeydown(event) {
  if (!previewOpen.value) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    closePreview();
  } else if (event.key === "ArrowLeft") {
    event.preventDefault();
    stepPreview(-1);
  } else if (event.key === "ArrowRight") {
    event.preventDefault();
    stepPreview(1);
  } else if (event.key === "Tab") {
    const items = focusables();
    if (!items.length) return;
    const first = items[0];
    const last = items.at(-1);
    if (event.shiftKey && (document.activeElement === first || !previewDialog.value?.contains(document.activeElement))) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && (document.activeElement === last || !previewDialog.value?.contains(document.activeElement))) {
      event.preventDefault();
      first.focus();
    }
  }
}

function handleAfterEnter() {
  previewDialog.value?.focus({ preventScroll: true });
}

function handleAfterLeave() {
  if (previewOpen.value || typeof document === "undefined") return;
  if (bodyLocked) {
    document.body.style.overflow = previousBodyOverflow;
    bodyLocked = false;
  }
  const target = triggerElement.value;
  triggerElement.value = null;
  if (target?.isConnected) nextTick(() => target.focus?.({ preventScroll: true }));
}

onMounted(() => {
  if (typeof ResizeObserver !== "undefined") {
    galleryObserver = new ResizeObserver((entries) => {
      const entry = entries.find((item) => item.target === galleryRoot.value);
      if (entry) syncVisibleProductCount(entry.contentRect.width);
    });
    if (galleryRoot.value) galleryObserver.observe(galleryRoot.value);
  } else if (typeof window !== "undefined") {
    windowResizeFallback = true;
    window.addEventListener("resize", handleWindowResize);
  }
  nextTick(() => syncVisibleProductCount());
});

watch(previewOpen, (open) => {
  if (typeof document === "undefined") return;
  if (open && !bodyLocked) {
    previousBodyOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    bodyLocked = true;
  }
  if (open) document.addEventListener("keydown", handleKeydown, true);
  else document.removeEventListener("keydown", handleKeydown, true);
});

onBeforeUnmount(() => {
  galleryObserver?.disconnect();
  if (windowResizeFallback && typeof window !== "undefined") {
    window.removeEventListener("resize", handleWindowResize);
  }
  if (typeof document === "undefined") return;
  document.removeEventListener("keydown", handleKeydown, true);
  if (bodyLocked) document.body.style.overflow = previousBodyOverflow;
});
</script>

<template>
  <div
    v-if="products.length || fixedSlots"
    ref="galleryRoot"
    class="pd-project-product-gallery"
    :class="{ 'is-fixed-slot': fixedSlots }"
    :style="galleryStyle"
    :role="products.length ? 'group' : undefined"
    :aria-hidden="products.length ? undefined : 'true'"
    :aria-label="products.length ? `${project.name}关联产品图片` : undefined"
  >
    <template v-for="product in visibleProducts" :key="product.key">
      <button
        v-if="product.hasCover && !failedThumbnails.has(product.key)"
        type="button"
        class="pd-project-product-thumb"
        :aria-label="`查看产品图片：${product.name}`"
        :title="product.name"
        data-ai-action="project.products.image.open"
        @click.stop="openPreview(product)"
      >
        <img :src="product.thumbnailUrl" :alt="`${product.name}缩略图`" loading="lazy" @error="thumbnailFailed(product.key)" />
      </button>
      <span v-else class="pd-project-product-thumb is-placeholder" role="img" :aria-label="`${product.name}暂无产品图片`" :title="product.name">
        <Package :size="17" aria-hidden="true" />
      </span>
    </template>
    <button
      v-if="hiddenProducts.length"
      type="button"
      class="pd-project-product-more"
      :aria-label="`查看其余 ${hiddenProducts.length} 个关联产品`"
      :title="`查看其余 ${hiddenProducts.length} 个关联产品`"
      data-ai-action="project.products.image.more"
      @click.stop="openPreview(hiddenProducts[0])"
    >+{{ hiddenProducts.length }}</button>
  </div>

  <Teleport to="body">
    <DevManagementLayerTransition kind="dialog" @after-enter="handleAfterEnter" @after-leave="handleAfterLeave">
      <div v-if="previewOpen && currentPreview" class="pd-project-image-layer" v-backdrop-dismiss="closePreview">
        <section
          ref="previewDialog"
          class="pd-project-image-dialog"
          role="dialog"
          aria-modal="true"
          :aria-label="`产品图片：${currentPreview.name}`"
          tabindex="-1"
          data-dev-management-layer-panel
          @click.stop
        >
          <header class="pd-project-image-head">
            <div class="pd-project-image-title">
              <strong>{{ currentPreview.name }}</strong>
              <span>{{ previewIndex + 1 }} / {{ previewProducts.length }}</span>
            </div>
            <button type="button" class="pd-project-image-close" aria-label="关闭产品图片" title="关闭" @click="closePreview"><X :size="18" /></button>
          </header>
          <div class="pd-project-image-body">
            <button type="button" class="pd-project-image-nav" aria-label="上一张产品图片" title="上一张" @click="stepPreview(-1)"><ChevronLeft :size="22" /></button>
            <div class="pd-project-image-stage">
              <img v-if="currentPreview.hasCover && !currentPreviewFailed" :key="currentPreview.key" :src="currentPreview.previewUrl" :alt="currentPreview.name" @error="currentPreviewFailed = true" />
              <div v-else class="pd-project-image-fallback" role="status"><Package :size="34" /><span>{{ currentPreview.hasCover ? "产品图片加载失败" : "该产品暂无封面图片" }}</span></div>
            </div>
            <button type="button" class="pd-project-image-nav" aria-label="下一张产品图片" title="下一张" @click="stepPreview(1)"><ChevronRight :size="22" /></button>
          </div>
        </section>
      </div>
    </DevManagementLayerTransition>
  </Teleport>
</template>

<style scoped>
.pd-project-product-gallery { display: inline-flex; width: max-content; max-width: 220px; min-width: 0; flex: 0 0 auto; flex-wrap: nowrap; align-items: center; gap: 5px; overflow: hidden; pointer-events: auto; }
.pd-project-product-gallery.is-fixed-slot { width: var(--pd-project-gallery-slot-width); height: 38px; min-width: var(--pd-project-gallery-slot-width); max-width: var(--pd-project-gallery-slot-width); flex-basis: var(--pd-project-gallery-slot-width); }
.pd-project-product-gallery.is-fixed-slot .pd-project-product-more { width: 38px; min-width: 38px; flex-basis: 38px; padding: 0; }
.pd-project-product-thumb { display: grid; width: 38px; height: 38px; flex: 0 0 38px; place-items: center; overflow: hidden; border: 1px solid #dbe3ec; border-radius: 5px; background: #f8fafc; padding: 0; color: #718096; cursor: zoom-in; }
.pd-project-product-more { display: inline-flex; min-width: 48px; height: 38px; flex: 0 0 auto; align-items: center; justify-content: center; border: 1px solid #dbe3ec; border-radius: 5px; background: #f8fafc; padding: 0 5px; color: #475569; cursor: pointer; font: inherit; font-size: 12px; font-variant-numeric: tabular-nums; }
.pd-project-product-more:hover { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; }
.pd-project-product-thumb img { display: block; width: 100%; height: 100%; object-fit: contain; }
.pd-project-product-thumb:hover { border-color: #93c5fd; background: #eff6ff; }
.pd-project-product-thumb:focus-visible, .pd-project-product-more:focus-visible, .pd-project-image-close:focus-visible, .pd-project-image-nav:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
.pd-project-product-thumb.is-placeholder { cursor: default; }
.pd-project-image-layer { position: fixed; inset: 0; z-index: 2200; display: flex; align-items: center; justify-content: center; background: rgb(15 23 42 / 48%); padding: 18px; }
.pd-project-image-dialog { display: flex; width: min(1040px, calc(var(--platform-layout-width, 100vw) - 36px)); height: min(760px, calc(100dvh - 36px)); min-height: 280px; flex-direction: column; overflow: hidden; border: 1px solid #dbe3ee; border-radius: 8px; outline: none; background: #fff; box-shadow: 0 18px 48px rgb(15 23 42 / 24%); }
.pd-project-image-head { display: flex; min-height: 58px; flex: 0 0 auto; align-items: center; justify-content: space-between; gap: 12px; border-bottom: 1px solid #e2e8f0; padding: 9px 14px; }
.pd-project-image-title { display: flex; min-width: 0; align-items: center; gap: 10px; }
.pd-project-image-title strong { overflow: hidden; color: #1f2937; font-size: 14px; text-overflow: ellipsis; white-space: nowrap; }
.pd-project-image-title span { flex: 0 0 auto; color: #64748b; font-size: 12px; font-variant-numeric: tabular-nums; }
.pd-project-image-close, .pd-project-image-nav { display: inline-flex; width: 36px; height: 36px; flex: 0 0 36px; align-items: center; justify-content: center; border: 1px solid #dbe3ec; border-radius: 6px; background: #fff; color: #475569; cursor: pointer; }
.pd-project-image-close:hover, .pd-project-image-nav:hover { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; }
.pd-project-image-body { display: grid; min-height: 0; flex: 1; grid-template-columns: 48px minmax(0, 1fr) 48px; align-items: center; gap: 10px; background: #f1f5f9; padding: 12px; }
.pd-project-image-stage { display: grid; width: 100%; height: 100%; min-width: 0; min-height: 0; place-items: center; overflow: auto; }
.pd-project-image-stage img { display: block; max-width: 100%; max-height: 100%; object-fit: contain; }
.pd-project-image-fallback { display: grid; justify-items: center; gap: 8px; color: #64748b; font-size: 13px; }
</style>
