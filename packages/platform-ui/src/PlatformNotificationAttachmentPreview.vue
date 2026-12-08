<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, useId, watch } from "vue";
import { ChevronLeft, ChevronRight, LoaderCircle, RotateCcw, X, ZoomIn, ZoomOut } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "./backdrop-dismiss.js";

const props = defineProps({
  attachment: { type: Object, required: true },
  fetchAttachment: { type: Function, required: true },
  elevated: { type: Boolean, default: false },
});
const emit = defineEmits(["close"]);
const titleId = `${useId()}-notification-attachment-title`;
const dialog = ref(null);
const closeButton = ref(null);
const viewport = ref(null);
const canvas = ref(null);
const loading = ref(true);
const rendering = ref(false);
const errorMessage = ref("");
const imageUrl = ref("");
const pdfDocument = shallowRef(null);
const pageNumber = ref(1);
const pageCount = ref(0);
const scale = ref(1);
const scalePercent = computed(() => Math.round(scale.value * 100));
let loadingTask = null;
let renderTask = null;
let resizeObserver = null;
let loadSequence = 0;
let renderSequence = 0;
let previousOverflow = "";

function close() {
  emit("close");
}

function releaseFile() {
  renderSequence += 1;
  renderTask?.cancel();
  renderTask = null;
  loadingTask?.destroy();
  loadingTask = null;
  pdfDocument.value = null;
  pageCount.value = 0;
  if (imageUrl.value) URL.revokeObjectURL(imageUrl.value);
  imageUrl.value = "";
}

async function renderPage() {
  const sequence = ++renderSequence;
  const previousTask = renderTask;
  if (previousTask) {
    previousTask.cancel();
    try { await previousTask.promise; } catch { /* Resizing or changing pages cancels the old render. */ }
    if (sequence !== renderSequence) return;
  }
  if (!pdfDocument.value || !viewport.value) return;
  rendering.value = true;
  try {
    const page = await pdfDocument.value.getPage(pageNumber.value);
    await nextTick();
    if (sequence !== renderSequence || !canvas.value) return;
    const original = page.getViewport({ scale: 1 });
    const availableWidth = Math.max(1, viewport.value.clientWidth - 48);
    const availableHeight = Math.max(1, viewport.value.clientHeight - 48);
    const fit = Math.min(availableWidth / original.width, availableHeight / original.height);
    const pageViewport = page.getViewport({ scale: fit * scale.value });
    const ratio = Math.min(window.devicePixelRatio || 1, 2, 8192 / pageViewport.width, 8192 / pageViewport.height);
    const element = canvas.value;
    element.width = Math.ceil(pageViewport.width * ratio);
    element.height = Math.ceil(pageViewport.height * ratio);
    element.style.width = `${pageViewport.width}px`;
    element.style.height = `${pageViewport.height}px`;
    const task = page.render({ canvasContext: element.getContext("2d"), viewport: pageViewport, transform: [ratio, 0, 0, ratio, 0, 0] });
    renderTask = task;
    await task.promise;
    if (sequence === renderSequence) errorMessage.value = "";
  } catch (error) {
    if (sequence === renderSequence && error?.name !== "RenderingCancelledException") errorMessage.value = "PDF 页面无法显示，请重试或下载原文件查看";
  } finally {
    if (sequence === renderSequence) {
      renderTask = null;
      rendering.value = false;
    }
  }
}

async function load() {
  const sequence = ++loadSequence;
  releaseFile();
  loading.value = true;
  rendering.value = false;
  errorMessage.value = "";
  pageNumber.value = 1;
  scale.value = 1;
  try {
    // Keep the authenticated request in the current client; external browsers
    // opened by DingTalk do not share its HttpOnly session cookie.
    const blob = props.attachment.file instanceof Blob ? props.attachment.file
      : await (await props.fetchAttachment(props.attachment.previewUrl)).blob();
    if (sequence !== loadSequence) return;
    if (blob.type.split(";", 1)[0] === "application/pdf" || /\.pdf$/i.test(props.attachment.name)) {
      const [{ getDocument, GlobalWorkerOptions, version }, { default: workerUrl }] = await Promise.all([
        import("pdfjs-dist"),
        import("pdfjs-dist/build/pdf.worker.min.mjs?url"),
      ]);
      if (sequence !== loadSequence) return;
      GlobalWorkerOptions.workerSrc = workerUrl;
      const supportUrl = import.meta.env.BASE_URL + (import.meta.env.DEV ? "node_modules/pdfjs-dist/" : `assets/pdfjs-${version}/`);
      const bytes = new Uint8Array(await blob.arrayBuffer());
      if (sequence !== loadSequence) return;
      const task = getDocument({ data: bytes, useSystemFonts: true, isEvalSupported: false,
        cMapUrl: `${supportUrl}cmaps/`, cMapPacked: true, standardFontDataUrl: `${supportUrl}standard_fonts/` });
      loadingTask = task;
      const pdf = await task.promise;
      if (sequence !== loadSequence) return;
      pdfDocument.value = pdf;
      pageCount.value = pdf.numPages;
      loading.value = false;
      await nextTick();
      await renderPage();
    } else if (blob.type.startsWith("image/") || /\.(png|jpe?g|jfif|gif|webp|bmp|avif|ico)$/i.test(props.attachment.name)) {
      imageUrl.value = URL.createObjectURL(blob);
    } else {
      throw new Error("此格式仅支持下载");
    }
  } catch (error) {
    if (sequence === loadSequence) errorMessage.value = error instanceof Error ? error.message : "附件预览失败，请重试";
  } finally {
    if (sequence === loadSequence) loading.value = false;
  }
}

function zoom(delta) {
  scale.value = Math.max(0.5, Math.min(3, scale.value + delta));
}

function handleKeydown(event) {
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    close();
    return;
  }
  if (event.key !== "Tab") return;
  const elements = [...dialog.value.querySelectorAll('button:not([disabled]), [tabindex="0"]')];
  const first = elements[0];
  const last = elements.at(-1);
  if (event.shiftKey && (document.activeElement === first || !dialog.value.contains(document.activeElement))) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (document.activeElement === last || !dialog.value.contains(document.activeElement))) {
    event.preventDefault();
    first.focus();
  }
}

watch([pageNumber, scale], () => { if (pdfDocument.value) void renderPage(); });
onMounted(() => {
  previousOverflow = document.body.style.overflow;
  document.body.style.overflow = "hidden";
  document.addEventListener("keydown", handleKeydown, true);
  closeButton.value?.focus();
  resizeObserver = new ResizeObserver(() => { if (pdfDocument.value) void renderPage(); });
  resizeObserver.observe(viewport.value);
  void load();
});
onBeforeUnmount(() => {
  loadSequence += 1;
  resizeObserver?.disconnect();
  document.removeEventListener("keydown", handleKeydown, true);
  releaseFile();
  document.body.style.overflow = previousOverflow;
});
</script>

<template>
  <Teleport to="body">
  <div class="notification-attachment-preview" :class="{ 'is-elevated': elevated }" v-backdrop-dismiss="close">
    <section ref="dialog" class="notification-attachment-preview-dialog" role="dialog" aria-modal="true" :aria-labelledby="titleId" @click.stop>
      <header>
        <h2 :id="titleId">{{ attachment.name }}</h2>
        <button ref="closeButton" type="button" aria-label="关闭附件预览" @click="close"><X :size="20" aria-hidden="true" /></button>
      </header>
      <div v-if="pageCount || imageUrl" class="notification-attachment-preview-toolbar" aria-label="预览工具">
        <template v-if="pageCount">
          <button type="button" aria-label="上一页" :disabled="pageNumber <= 1 || rendering" @click="pageNumber--"><ChevronLeft :size="18" aria-hidden="true" /></button>
          <span aria-live="polite">{{ pageNumber }} / {{ pageCount }}</span>
          <button type="button" aria-label="下一页" :disabled="pageNumber >= pageCount || rendering" @click="pageNumber++"><ChevronRight :size="18" aria-hidden="true" /></button>
        </template>
        <button type="button" aria-label="缩小预览" :disabled="scale <= 0.5" @click="zoom(-0.25)"><ZoomOut :size="17" aria-hidden="true" /></button>
        <button type="button" aria-label="重置预览大小" @click="scale = 1"><RotateCcw :size="16" aria-hidden="true" />{{ scalePercent }}%</button>
        <button type="button" aria-label="放大预览" :disabled="scale >= 3" @click="zoom(0.25)"><ZoomIn :size="17" aria-hidden="true" /></button>
      </div>
      <div ref="viewport" class="notification-attachment-preview-viewport" tabindex="0" aria-label="附件内容" :aria-busy="loading || rendering">
        <p v-if="loading" role="status"><LoaderCircle class="is-spinning" :size="20" aria-hidden="true" />正在加载附件…</p>
        <div v-else-if="errorMessage" class="notification-attachment-preview-error" role="alert"><p>{{ errorMessage }}</p><button type="button" @click="load">重试</button></div>
        <img v-else-if="imageUrl" :src="imageUrl" :alt="attachment.name" :style="{ transform: `scale(${scale})` }" @error="errorMessage = '图片无法预览，请重试或下载原文件查看'" />
        <canvas v-show="pageCount && !loading && !errorMessage" ref="canvas" role="img" :aria-label="`${attachment.name} 第 ${pageNumber} 页`" />
      </div>
    </section>
  </div>
  </Teleport>
</template>

<style scoped>
.notification-attachment-preview{--preview-surface:#fff;--preview-border:#e2e8f0;--preview-text:#475569;position:fixed;inset:0;z-index:180;display:grid;place-items:center;background:rgb(15 23 42 / 60%);padding:24px}
.notification-attachment-preview.is-elevated{z-index:240}
.notification-attachment-preview-dialog{display:flex;width:min(1100px,calc(100vw - 48px));height:calc(100dvh - 48px);max-height:960px;flex-direction:column;overflow:hidden;border:1px solid var(--preview-border);border-radius:10px;background:var(--preview-surface);box-shadow:0 20px 64px rgb(15 23 42 / 28%)}
header{display:flex;flex-shrink:0;align-items:center;gap:16px;border-bottom:1px solid var(--preview-border);padding:10px 16px 10px 24px}h2{min-width:0;flex:1;overflow:hidden;margin:0;color:#0f172a;font-size:16px;text-overflow:ellipsis;white-space:nowrap}button{display:inline-flex;min-width:36px;min-height:36px;align-items:center;justify-content:center;gap:6px;border:0;border-radius:6px;background:transparent;color:var(--preview-text);font:inherit;cursor:pointer}button:hover:not(:disabled){background:#eff6ff;color:#2563eb}button:focus-visible{outline:2px solid #2563eb;outline-offset:2px}button:disabled{opacity:.45;cursor:default}
.notification-attachment-preview-toolbar{display:flex;min-height:46px;flex-shrink:0;align-items:center;justify-content:center;gap:8px;border-bottom:1px solid var(--preview-border);padding:4px 12px;color:var(--preview-text);font-size:12px}.notification-attachment-preview-toolbar span{min-width:44px;text-align:center;font-variant-numeric:tabular-nums}.notification-attachment-preview-viewport{display:flex;min-height:0;flex:1;flex-direction:column;align-items:center;overflow:auto;background:#e2e8f0;padding:24px}.notification-attachment-preview-viewport>p,.notification-attachment-preview-error{display:flex;align-items:center;justify-content:center;gap:8px;margin:auto;color:var(--preview-text);font-size:14px}.notification-attachment-preview-error{flex-direction:column}.notification-attachment-preview-error button{border:1px solid #cbd5e1;background:var(--preview-surface);padding:0 16px}.notification-attachment-preview-viewport img{max-width:100%;max-height:100%;margin:auto;object-fit:contain;transform-origin:center center}.notification-attachment-preview-viewport canvas{display:block;flex-shrink:0;margin:auto;background:var(--preview-surface);box-shadow:0 2px 12px rgb(15 23 42 / 20%)}.is-spinning{animation:attachment-spin 1s linear infinite}@keyframes attachment-spin{to{transform:rotate(360deg)}}
</style>
