<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { LoaderCircle, RotateCcw, X, ZoomIn, ZoomOut } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "./backdrop-dismiss.js";

const props = defineProps({
  open: { type: Boolean, default: false },
  source: { type: String, default: "" },
});

const emit = defineEmits(["close"]);
const MIN_SCALE = 0.25;
const MAX_SCALE = 4;
const SCALE_STEP = 0.25;
const dialogRef = ref(null);
const viewportRef = ref(null);
const imageRef = ref(null);
const closeButtonRef = ref(null);
const scale = ref(1);
const fitSize = ref({ width: 0, height: 0 });
const imageLoaded = ref(false);
const imageError = ref(false);
const panEnabled = ref(false);
const panActive = ref(false);
const titleId = `${useId()}-platform-image-preview-title`;
const panState = {
  pointerId: null,
  startX: 0,
  startY: 0,
  startScrollLeft: 0,
  startScrollTop: 0,
  moved: false,
};
let resizeObserver = null;
let suppressClick = false;
let suppressClickTimer = null;

const scalePercent = computed(() => Math.round(scale.value * 100));
const canZoomOut = computed(() => scale.value > MIN_SCALE);
const canZoomIn = computed(() => scale.value < MAX_SCALE);
const imageStyle = computed(() => ({
  width: fitSize.value.width ? `${Math.round(fitSize.value.width * scale.value)}px` : undefined,
  height: fitSize.value.height ? `${Math.round(fitSize.value.height * scale.value)}px` : undefined,
}));

function close() {
  releasePan();
  emit("close");
}

function clampScale(value) {
  return Math.min(MAX_SCALE, Math.max(MIN_SCALE, value));
}

function setScale(value) {
  const numericValue = Number(value);
  const nextScale = clampScale(Number.isFinite(numericValue) ? numericValue : 1);
  if (nextScale === scale.value) return;
  const viewport = viewportRef.value;
  const previousScale = scale.value;
  const centerX = viewport ? viewport.scrollLeft + viewport.clientWidth / 2 : 0;
  const centerY = viewport ? viewport.scrollTop + viewport.clientHeight / 2 : 0;
  scale.value = nextScale;
  nextTick(() => {
    if (!viewport?.isConnected) return;
    const ratio = nextScale / previousScale;
    viewport.scrollLeft = Math.max(0, centerX * ratio - viewport.clientWidth / 2);
    viewport.scrollTop = Math.max(0, centerY * ratio - viewport.clientHeight / 2);
    updatePanAvailability();
  });
}

function zoomIn() {
  setScale(scale.value + SCALE_STEP);
}

function zoomOut() {
  setScale(scale.value - SCALE_STEP);
}

function resetZoom() {
  setScale(1);
}

function toggleZoom() {
  setScale(scale.value === 1 ? 2 : 1);
}

function cssPixels(value) {
  return Number.parseFloat(value) || 0;
}

function updateFitSize() {
  const viewport = viewportRef.value;
  const image = imageRef.value;
  if (!viewport || !image?.naturalWidth || !image?.naturalHeight) return;
  const styles = window.getComputedStyle(viewport);
  const availableWidth = Math.max(
    1,
    viewport.clientWidth - cssPixels(styles.paddingLeft) - cssPixels(styles.paddingRight),
  );
  const availableHeight = Math.max(
    1,
    viewport.clientHeight - cssPixels(styles.paddingTop) - cssPixels(styles.paddingBottom),
  );
  const fitRatio = Math.min(
    1,
    availableWidth / image.naturalWidth,
    availableHeight / image.naturalHeight,
  );
  const nextFitSize = {
    width: Math.max(1, Math.round(image.naturalWidth * fitRatio)),
    height: Math.max(1, Math.round(image.naturalHeight * fitRatio)),
  };
  if (
    nextFitSize.width !== fitSize.value.width
    || nextFitSize.height !== fitSize.value.height
  ) fitSize.value = nextFitSize;
  nextTick(updatePanAvailability);
}

function handleImageLoad() {
  imageError.value = false;
  imageLoaded.value = true;
  updateFitSize();
}

function handleImageError() {
  imageLoaded.value = false;
  imageError.value = true;
  panEnabled.value = false;
  releasePan();
}

function handleWheel(event) {
  event.preventDefault();
  if (panActive.value) return;
  if (event.deltaY < 0) zoomIn();
  else if (event.deltaY > 0) zoomOut();
}

function updatePanAvailability() {
  const viewport = viewportRef.value;
  const enabled = Boolean(
    imageLoaded.value
    && viewport
    && (
      viewport.scrollWidth - viewport.clientWidth > 1
      || viewport.scrollHeight - viewport.clientHeight > 1
    )
  );
  panEnabled.value = enabled;
  if (!enabled) releasePan();
}

function clearClickSuppression() {
  suppressClick = false;
  window.clearTimeout(suppressClickTimer);
  suppressClickTimer = null;
}

function suppressDragClick() {
  suppressClick = true;
  window.clearTimeout(suppressClickTimer);
  suppressClickTimer = window.setTimeout(clearClickSuppression, 0);
}

function releasePan({ preventClick = false } = {}) {
  document.removeEventListener("pointerup", handlePanPointerUp, true);
  document.removeEventListener("pointercancel", handlePanPointerCancel, true);
  window.removeEventListener("blur", cancelPan);
  const viewport = viewportRef.value;
  const pointerId = panState.pointerId;
  const moved = panState.moved;
  panState.pointerId = null;
  panState.moved = false;
  panActive.value = false;
  if (pointerId !== null && viewport?.hasPointerCapture?.(pointerId)) {
    viewport.releasePointerCapture(pointerId);
  }
  if (preventClick && moved) suppressDragClick();
}

function cancelPan() {
  releasePan();
}

function handlePanPointerDown(event) {
  if (
    !panEnabled.value
    || panState.pointerId !== null
    || event.isPrimary === false
    || (event.pointerType === "mouse" && event.button !== 0)
  ) return;
  const viewport = viewportRef.value;
  if (!viewport) return;
  panState.pointerId = event.pointerId;
  panState.startX = event.clientX;
  panState.startY = event.clientY;
  panState.startScrollLeft = viewport.scrollLeft;
  panState.startScrollTop = viewport.scrollTop;
  panState.moved = false;
  panActive.value = true;
  // Before movement starts there is no pointer capture: release may happen
  // over the toolbar or outside the viewport. Always clear the pending pan.
  document.addEventListener("pointerup", handlePanPointerUp, true);
  document.addEventListener("pointercancel", handlePanPointerCancel, true);
  window.addEventListener("blur", cancelPan);
}

function handlePanPointerMove(event) {
  if (!panActive.value || panState.pointerId !== event.pointerId) return;
  if (event.pointerType === "mouse" && event.buttons === 0) {
    releasePan();
    return;
  }
  const viewport = viewportRef.value;
  if (!viewport) return;
  const deltaX = event.clientX - panState.startX;
  const deltaY = event.clientY - panState.startY;
  if (!panState.moved && Math.hypot(deltaX, deltaY) < 3) return;
  // Capture only once dragging begins. Capturing on press redirects an
  // ordinary backdrop click to the viewport and prevents dismissal.
  if (!panState.moved) viewport.setPointerCapture?.(event.pointerId);
  panState.moved = true;
  event.preventDefault();
  viewport.scrollLeft = panState.startScrollLeft - deltaX;
  viewport.scrollTop = panState.startScrollTop - deltaY;
}

function handlePanPointerUp(event) {
  if (panState.pointerId !== event.pointerId) return;
  releasePan({ preventClick: true });
}

function handlePanPointerCancel(event) {
  if (panState.pointerId !== event.pointerId) return;
  releasePan();
}

function handleViewportClick(event) {
  if (!suppressClick) return;
  clearClickSuppression();
  event.preventDefault();
  event.stopPropagation();
}

function keepFocusInDialog(event) {
  const dialog = dialogRef.value;
  const focusable = [...(dialog?.querySelectorAll?.(
    'button:not([disabled]), [tabindex]:not([tabindex="-1"])',
  ) || [])];
  if (!focusable.length) return;
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  const active = document.activeElement;
  if (event.shiftKey && (active === first || !dialog.contains(active))) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (active === last || !dialog.contains(active))) {
    event.preventDefault();
    first.focus();
  }
}

function handleDialogKeydown(event) {
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopPropagation();
    close();
    return;
  }
  if (event.key === "Tab") {
    keepFocusInDialog(event);
    return;
  }
  if (["+", "="].includes(event.key)) {
    event.preventDefault();
    zoomIn();
  } else if (["-", "_"].includes(event.key)) {
    event.preventDefault();
    zoomOut();
  } else if (event.key === "0") {
    event.preventDefault();
    resetZoom();
  }
}

watch(viewportRef, (viewport) => {
  resizeObserver?.disconnect();
  resizeObserver = null;
  if (!viewport || typeof ResizeObserver === "undefined") return;
  resizeObserver = new ResizeObserver(updateFitSize);
  resizeObserver.observe(viewport);
});

watch([() => props.open, () => props.source], async ([open]) => {
  releasePan();
  clearClickSuppression();
  scale.value = 1;
  fitSize.value = { width: 0, height: 0 };
  imageLoaded.value = false;
  imageError.value = false;
  panEnabled.value = false;
  if (!open) return;
  await nextTick();
  if (viewportRef.value) {
    viewportRef.value.scrollLeft = 0;
    viewportRef.value.scrollTop = 0;
  }
  if (imageRef.value?.complete) {
    if (imageRef.value.naturalWidth) handleImageLoad();
    else handleImageError();
  }
  closeButtonRef.value?.focus?.({ preventScroll: true });
}, { immediate: true });

onBeforeUnmount(() => {
  releasePan();
  clearClickSuppression();
  resizeObserver?.disconnect();
  resizeObserver = null;
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open && source"
      ref="dialogRef"
      class="platform-image-preview"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="titleId"
      @keydown="handleDialogKeydown"
    >
      <h2 :id="titleId" class="platform-image-preview-sr-only">图片预览</h2>

      <div
        ref="viewportRef"
        class="platform-image-preview-viewport"
        :class="{ 'is-pannable': panEnabled, 'is-dragging': panActive }"
        role="region"
        aria-label="图片查看区域"
        tabindex="0"
        @click.capture="handleViewportClick"
        @pointerdown="handlePanPointerDown"
        @pointermove="handlePanPointerMove"
        @pointerup="handlePanPointerUp"
        @pointercancel="handlePanPointerCancel"
        @lostpointercapture="handlePanPointerCancel"
        @wheel="handleWheel"
      >
        <div
          class="platform-image-preview-canvas"
          v-backdrop-dismiss="close"
        >
          <div v-if="!imageLoaded && !imageError" class="platform-image-preview-loading" role="status">
            <LoaderCircle class="platform-image-preview-spinner" aria-hidden="true" />
            正在加载图片...
          </div>
          <div v-if="imageError" class="platform-image-preview-error" role="alert">图片加载失败</div>
          <img
            v-show="imageLoaded"
            ref="imageRef"
            :src="source"
            alt="图片原图预览"
            class="platform-image-preview-source"
            :style="imageStyle"
            draggable="false"
            @load="handleImageLoad"
            @error="handleImageError"
            @dblclick.stop="toggleZoom"
          />
        </div>
      </div>

      <button
        ref="closeButtonRef"
        type="button"
        class="platform-image-preview-close"
        aria-label="关闭图片预览"
        title="关闭"
        @click="close"
      >
        <X :size="20" aria-hidden="true" />
      </button>

      <div class="platform-image-preview-toolbar" role="toolbar" aria-label="图片缩放">
        <button
          type="button"
          class="platform-image-preview-tool"
          :disabled="!canZoomOut"
          aria-label="缩小图片"
          title="缩小（-）"
          @click="zoomOut"
        >
          <ZoomOut :size="20" aria-hidden="true" />
        </button>
        <button
          type="button"
          class="platform-image-preview-tool platform-image-preview-reset"
          :aria-label="`恢复适应窗口，当前缩放 ${scalePercent}%`"
          title="恢复适应窗口（0）"
          @click="resetZoom"
        >
          <RotateCcw :size="16" aria-hidden="true" />
          <span aria-live="polite">{{ scalePercent }}%</span>
        </button>
        <button
          type="button"
          class="platform-image-preview-tool"
          :disabled="!canZoomIn"
          aria-label="放大图片"
          title="放大（+）"
          @click="zoomIn"
        >
          <ZoomIn :size="20" aria-hidden="true" />
        </button>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.platform-image-preview {
  position: fixed;
  z-index: 1300;
  inset: 0;
  background: rgb(2 6 23 / 70%);
}

.platform-image-preview-viewport {
  position: absolute;
  inset: 0;
  box-sizing: border-box;
  overflow: auto;
  overscroll-behavior: contain;
  padding: 24px 24px 96px;
}

.platform-image-preview-viewport.is-pannable {
  cursor: grab;
  touch-action: none;
}

.platform-image-preview-viewport.is-dragging,
.platform-image-preview-viewport.is-dragging * {
  cursor: grabbing;
}

.platform-image-preview-canvas {
  display: grid;
  width: max-content;
  min-width: 100%;
  height: max-content;
  min-height: 100%;
  place-items: center;
}

.platform-image-preview-loading {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #fff;
  font-size: 14px;
  font-weight: 500;
}

.platform-image-preview-spinner {
  width: 20px;
  height: 20px;
  animation: platform-image-preview-spin 1s linear infinite;
}

.platform-image-preview-error {
  border-radius: 6px;
  background: #fff;
  padding: 12px 16px;
  color: #dc2626;
  font-size: 14px;
  font-weight: 500;
}

.platform-image-preview-source {
  display: block;
  flex-shrink: 0;
  object-fit: contain;
  user-select: none;
  box-shadow: 0 25px 50px -12px rgb(0 0 0 / 45%);
}

.platform-image-preview-close {
  position: absolute;
  z-index: 20;
  top: 24px;
  right: 24px;
  display: inline-flex;
  width: 44px;
  height: 44px;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 6px;
  background: rgb(255 255 255 / 95%);
  color: #475569;
  cursor: pointer;
  font: inherit;
  padding: 0;
  box-shadow: 0 10px 24px rgb(15 23 42 / 20%);
  transition: color 160ms ease, background-color 160ms ease;
}

.platform-image-preview-close:hover {
  background: #fff;
  color: #0f172a;
}

.platform-image-preview-toolbar {
  position: absolute;
  z-index: 20;
  bottom: 24px;
  left: 50%;
  display: flex;
  align-items: center;
  gap: 4px;
  border: 1px solid rgb(255 255 255 / 20%);
  border-radius: 6px;
  background: rgb(255 255 255 / 95%);
  padding: 4px;
  box-shadow: 0 20px 25px -5px rgb(15 23 42 / 18%), 0 8px 10px -6px rgb(15 23 42 / 12%);
  transform: translateX(-50%);
  backdrop-filter: blur(4px);
}

.platform-image-preview-tool {
  display: inline-flex;
  width: 44px;
  height: 44px;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #475569;
  cursor: pointer;
  font: inherit;
  padding: 0;
  transition: color 160ms ease, background-color 160ms ease;
}

.platform-image-preview-tool:hover:not(:disabled) {
  background: #f1f5f9;
  color: #1d4ed8;
}

.platform-image-preview-tool:disabled {
  color: #cbd5e1;
  cursor: not-allowed;
}

.platform-image-preview-reset {
  width: auto;
  min-width: 80px;
  gap: 6px;
  padding: 0 8px;
  font-size: 14px;
  font-variant-numeric: tabular-nums;
  font-weight: 600;
}

.platform-image-preview-close:focus-visible,
.platform-image-preview-tool:focus-visible {
  outline: 2px solid #3b82f6;
  outline-offset: 2px;
}

.platform-image-preview-viewport:focus-visible {
  outline: 2px solid #3b82f6;
  outline-offset: -2px;
}

.platform-image-preview-sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
}

@keyframes platform-image-preview-spin {
  to { transform: rotate(360deg); }
}

@media (max-width: 640px) {
  html:not([data-platform-layout="desktop"]) .platform-image-preview-viewport {
    padding: 16px 16px 96px;
  }

  html:not([data-platform-layout="desktop"]) .platform-image-preview-close {
    top: 16px;
    right: 16px;
  }

  html:not([data-platform-layout="desktop"]) .platform-image-preview-toolbar {
    bottom: 16px;
  }
}
</style>
