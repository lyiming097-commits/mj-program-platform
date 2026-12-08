<script setup>
// Adapted from competitive/shared/PdfPreview.vue; kept inside this App.
import { nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import { ChevronLeft, ChevronRight, Minus, Plus } from "@lucide/vue";
import { openExpenseAttachmentPdf } from "@/utils/expenseAttachmentPdf";

const props = defineProps({ blob: { type: Blob, required: true }, name: { type: String, default: "PDF" }, zoomEnabled: { type: Boolean, default: false } });
const emit = defineEmits(["page-width"]);
const container = ref(null);
const canvas = ref(null);
const documentRef = shallowRef(null);
const loading = shallowRef(true);
const error = shallowRef("");
const pageNumber = shallowRef(1);
const pageCount = shallowRef(0);
const zoom = ref(1);
let loadingTask = null;
let renderTask = null;
let resizeObserver = null;
let loadSequence = 0;
let renderSequence = 0;

async function renderPage() {
  const sequence = ++renderSequence;
  if (renderTask) {
    renderTask.cancel();
    try { await renderTask.promise; } catch { /* A canceled render is expected. */ }
    if (sequence !== renderSequence) return;
    renderTask = null;
  }
  const pdf = documentRef.value;
  if (!pdf || !container.value) return;
  try {
    const page = await pdf.getPage(pageNumber.value);
    await nextTick();
    if (sequence !== renderSequence || !canvas.value) return;
    const base = page.getViewport({ scale: 1 });
    const style = getComputedStyle(container.value);
    const availableWidth = Math.max(1, container.value.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight));
    const availableHeight = Math.max(1, container.value.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom));
    emit("page-width", availableHeight * base.width / base.height);
    const viewport = page.getViewport({ scale: Math.min(availableWidth / base.width, availableHeight / base.height) * zoom.value });
    const targetRatio = window.matchMedia("(min-width: 768px)").matches ? Math.max(2, window.devicePixelRatio || 1) : window.devicePixelRatio || 1;
    const pixelRatio = Math.max(0.1, Math.min(targetRatio, 2, 8192 / viewport.width, 8192 / viewport.height));
    const element = canvas.value;
    element.width = Math.ceil(viewport.width * pixelRatio);
    element.height = Math.ceil(viewport.height * pixelRatio);
    element.style.width = `${viewport.width}px`;
    element.style.height = `${viewport.height}px`;
    const task = page.render({ canvasContext: element.getContext("2d"), viewport, transform: pixelRatio === 1 ? undefined : [pixelRatio, 0, 0, pixelRatio, 0, 0] });
    renderTask = task;
    try { await task.promise; } finally { if (renderTask === task) renderTask = null; }
    if (sequence === renderSequence) error.value = "";
  } catch (reason) {
    if (sequence === renderSequence && reason?.name !== "RenderingCancelledException") error.value = "PDF 页面暂时无法显示，请下载原件查看";
  }
}

async function loadPdf(blob) {
  const sequence = ++loadSequence;
  renderSequence += 1;
  renderTask?.cancel();
  loadingTask?.destroy();
  documentRef.value = null;
  error.value = "";
  loading.value = true;
  pageNumber.value = 1;
  pageCount.value = 0;
  zoom.value = 1;
  try {
    const data = new Uint8Array(await blob.arrayBuffer());
    if (sequence !== loadSequence) return;
    const task = openExpenseAttachmentPdf(data);
    loadingTask = task;
    const pdf = await task.promise;
    if (sequence !== loadSequence) { await pdf.destroy(); return; }
    documentRef.value = pdf;
    pageCount.value = pdf.numPages;
    loading.value = false;
    await nextTick();
    await renderPage();
  } catch (reason) {
    if (sequence === loadSequence) {
      loading.value = false;
      error.value = reason?.name === "PasswordException" ? "PDF 已加密，请解密后重新上传"
        : "PDF 文件损坏或格式不完整，请重新上传或下载原件查看";
    }
  }
}

function changePage(delta) {
  pageNumber.value = Math.max(1, Math.min(pageCount.value, pageNumber.value + delta));
}

watch(() => props.blob, loadPdf, { immediate: true });
watch(pageNumber, () => { if (documentRef.value) renderPage(); });
watch(zoom, () => { if (documentRef.value) renderPage(); });
onMounted(() => {
  resizeObserver = new ResizeObserver(() => { if (documentRef.value) renderPage(); });
  resizeObserver.observe(container.value);
});
onBeforeUnmount(() => {
  loadSequence += 1;
  renderSequence += 1;
  resizeObserver?.disconnect();
  renderTask?.cancel();
  loadingTask?.destroy();
});
</script>

<template>
  <div class="pdf-viewer" :class="{ 'pdf-viewer--zoom-controls': zoomEnabled }" :aria-label="`PDF 预览：${name}`">
    <div v-if="pageCount" class="pdf-toolbar">
      <div class="pdf-page-controls">
        <button type="button" title="上一页" aria-label="上一页" :disabled="pageNumber <= 1" @click="changePage(-1)"><ChevronLeft :size="18" /></button>
        <span aria-live="polite">{{ pageNumber }} / {{ pageCount }}</span>
        <button type="button" title="下一页" aria-label="下一页" :disabled="pageNumber >= pageCount" @click="changePage(1)"><ChevronRight :size="18" /></button>
      </div>
      <div v-if="zoomEnabled" class="pdf-page-controls">
        <button type="button" aria-label="缩小 PDF" :disabled="zoom <= 1" @click="zoom = Math.max(1, zoom - .5)"><Minus :size="16" /></button>
        <button type="button" class="pdf-fit" aria-label="适应窗口" @click="zoom = 1">适应</button>
        <button type="button" aria-label="放大 PDF" :disabled="zoom >= 3" @click="zoom = Math.min(3, zoom + .5)"><Plus :size="16" /></button>
      </div>
    </div>
    <div ref="container" class="pdf-page" :class="{ 'pdf-page--zoomed': zoom > 1 }" :aria-busy="loading" :tabindex="zoomEnabled ? 0 : undefined" :aria-label="zoomEnabled ? 'PDF 页面，可滚动查看放大内容' : undefined">
      <p v-if="loading" role="status">正在读取 PDF...</p>
      <p v-else-if="error" role="alert">{{ error }}</p>
      <canvas v-show="pageCount && !error" ref="canvas" role="img" :aria-label="`${name} 第 ${pageNumber} 页`" />
    </div>
  </div>
</template>

<style scoped>
.pdf-viewer { display: flex; width: 100%; height: 100%; min-width: 0; min-height: 0; flex-direction: column; }
.pdf-toolbar { display: flex; min-height: 46px; flex: 0 0 auto; align-items: center; justify-content: center; gap: 24px; border-bottom: 1px solid #e2e8f0; background: #fff; color: #334155; }
.pdf-page-controls { display: flex; align-items: center; gap: 7px; }
.pdf-toolbar span { min-width: 44px; font-size: 12px; text-align: center; font-variant-numeric: tabular-nums; }
.pdf-toolbar button { display: grid; width: 36px; height: 36px; place-items: center; border: 0; border-radius: 6px; background: transparent; color: #334155; }
.pdf-toolbar button:hover:not(:disabled) { background: #eff6ff; }
.pdf-toolbar button:disabled { color: #94a3b8; }
.pdf-page { display: grid; min-width: 0; min-height: 0; flex: 1; place-items: center; overflow: hidden; padding: 16px; text-align: center; }
.pdf-page canvas { display: block; max-width: 100%; max-height: 100%; background: #fff; box-shadow: 0 2px 12px rgba(0, 0, 0, .28); }
.pdf-page p { margin: 22px auto; color: #cbd5e1; font-size: 13px; }
.pdf-page--zoomed { display: block; overflow: auto; }
.pdf-page--zoomed canvas { max-width: none; max-height: none; margin: auto; }
.pdf-toolbar .pdf-fit { width: auto; padding: 0 8px; font-size: 12px; }
.pdf-viewer--zoom-controls .pdf-toolbar { gap: 8px; }
@media (max-width: 767px) { .pdf-toolbar { justify-content: space-around; gap: 4px; }.pdf-page { padding: 8px; } }
</style>
