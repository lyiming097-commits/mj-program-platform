<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import { ChevronLeft, ChevronRight } from "@lucide/vue";
import { getDocument, GlobalWorkerOptions } from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";

GlobalWorkerOptions.workerSrc = workerUrl;

const props = defineProps({ blob: { type: Blob, required: true }, name: { type: String, default: "PDF" } });
const emit = defineEmits(["error", "ready"]);
const container = ref(null);
const canvas = ref(null);
const documentRef = shallowRef(null);
const loading = shallowRef(true);
const error = shallowRef("");
const pageNumber = shallowRef(1);
const pageCount = shallowRef(0);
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
    const viewport = page.getViewport({ scale: Math.min(availableWidth / base.width, availableHeight / base.height) });

    const pixelRatio = Math.max(0.1, Math.min(window.devicePixelRatio || 1, 2, 8192 / viewport.width, 8192 / viewport.height));
    const element = canvas.value;
    element.width = Math.ceil(viewport.width * pixelRatio);
    element.height = Math.ceil(viewport.height * pixelRatio);
    element.style.width = `${viewport.width}px`;
    element.style.height = `${viewport.height}px`;
    const task = page.render({ canvasContext: element.getContext("2d"), viewport, transform: pixelRatio === 1 ? undefined : [pixelRatio, 0, 0, pixelRatio, 0, 0] });
    renderTask = task;
    try { await task.promise; } finally { if (renderTask === task) renderTask = null; }
    if (sequence === renderSequence) { error.value = ""; emit("ready"); }
  } catch (reason) {
    if (sequence === renderSequence && reason?.name !== "RenderingCancelledException") { error.value = reason.message || "PDF 页面渲染失败"; emit("error", error.value); }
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
  try {
    const bytes = new Uint8Array(await blob.arrayBuffer());
    if (sequence !== loadSequence) return;
    loadingTask = getDocument({ data: bytes, useSystemFonts: true, isEvalSupported: false });
    const pdf = await loadingTask.promise;
    if (sequence !== loadSequence) { await pdf.destroy(); return; }
    documentRef.value = pdf;
    pageCount.value = pdf.numPages;
    loading.value = false;
    await nextTick();
    await renderPage();
  } catch (reason) {
    if (sequence === loadSequence) {
      loading.value = false;
      error.value = reason.message || "PDF 文件读取失败"; emit("error", error.value);
    }
  }
}

defineExpose({ pageNumber, surface:()=>canvas.value, async goToPage(page){ if(!Number.isInteger(page)||page<1||page>pageCount.value)throw new Error('原 PDF 页码已不存在。');pageNumber.value=page;await nextTick();await renderPage();} });
function changePage(delta) {
  pageNumber.value = Math.max(1, Math.min(pageCount.value, pageNumber.value + delta));
}

watch(() => props.blob, loadPdf, { immediate: true });
watch(pageNumber, () => { if (documentRef.value) renderPage(); });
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
  <div class="pdf-viewer" :aria-label="`PDF 预览：${name}`">
    <div v-if="pageCount" class="pdf-toolbar">
      <div class="pdf-page-controls">
        <button type="button" title="上一页" aria-label="上一页" :disabled="pageNumber <= 1" @click="changePage(-1)"><ChevronLeft :size="18" /></button>
        <span aria-live="polite">{{ pageNumber }} / {{ pageCount }}</span>
        <button type="button" title="下一页" aria-label="下一页" :disabled="pageNumber >= pageCount" @click="changePage(1)"><ChevronRight :size="18" /></button>
      </div>
    </div>
    <div ref="container" class="pdf-page" :aria-busy="loading">
      <p v-if="error" role="alert">{{ error }}</p>
      <canvas v-show="pageCount && !error" ref="canvas" role="img" :aria-label="`${name} 第 ${pageNumber} 页`" />
    </div>
  </div>
</template>

<style scoped>
.pdf-viewer { display: flex; width: 100%; height: 100%; min-height: 0; flex-direction: column; }
.pdf-toolbar { display: flex; min-height: 46px; flex: 0 0 auto; align-items: center; justify-content: center; gap: 24px; border-bottom: 1px solid #e2e8f0; background: #fff; color: #334155; }
.pdf-page-controls { display: flex; align-items: center; gap: 7px; }
.pdf-toolbar span { min-width: 44px; font-size: 12px; text-align: center; font-variant-numeric: tabular-nums; }
.pdf-toolbar button { display: grid; width: 36px; height: 36px; place-items: center; border: 0; border-radius: 6px; background: transparent; color: #334155; }
.pdf-toolbar button:hover:not(:disabled) { background: #eff6ff; }
.pdf-toolbar button:disabled { color: #94a3b8; }
.pdf-page { display: grid; min-width: 0; min-height: 0; flex: 1; place-items: center; overflow: hidden; padding: 16px; text-align: center; }
.pdf-page canvas { display: block; max-width: 100%; max-height: 100%; background: #fff; box-shadow: 0 2px 12px rgba(0, 0, 0, .28); }
.pdf-page p { margin: 22px auto; color: var(--mj-muted); font-size: 13px; }
</style>
