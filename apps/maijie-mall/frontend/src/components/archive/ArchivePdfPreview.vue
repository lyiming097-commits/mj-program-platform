<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { ChevronLeft, ChevronRight } from 'lucide-vue-next'
import { getDocument, GlobalWorkerOptions } from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'

const resolvedWorkerUrl = new URL(workerUrl, window.location.href)
resolvedWorkerUrl.searchParams.set('v', 'mall-pdf-worker-mime-1')
GlobalWorkerOptions.workerSrc = resolvedWorkerUrl.href

const props = defineProps({
  blob: { type: Blob, required: true },
  name: { type: String, default: 'PDF' },
})
const emit = defineEmits(['page-width'])

const container = ref(null)
const canvas = ref(null)
const documentRef = shallowRef(null)
const loading = shallowRef(true)
const error = shallowRef('')
const pageNumber = shallowRef(1)
const pageCount = shallowRef(0)

let loadingTask = null
let renderTask = null
let resizeObserver = null
let loadSequence = 0
let renderSequence = 0

async function renderPage() {
  const sequence = ++renderSequence
  if (renderTask) {
    renderTask.cancel()
    try {
      await renderTask.promise
    } catch {
      // Cancellation is expected when the page or viewport changes.
    }
    if (sequence !== renderSequence) return
    renderTask = null
  }

  const pdf = documentRef.value
  if (!pdf || !container.value) return

  try {
    const page = await pdf.getPage(pageNumber.value)
    await nextTick()
    if (sequence !== renderSequence || !canvas.value) return

    const baseViewport = page.getViewport({ scale: 1 })
    const style = getComputedStyle(container.value)
    const availableWidth = Math.max(
      1,
      container.value.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight),
    )
    const availableHeight = Math.max(
      1,
      container.value.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom),
    )
    emit('page-width', availableHeight * baseViewport.width / baseViewport.height)

    const viewport = page.getViewport({
      scale: Math.min(availableWidth / baseViewport.width, availableHeight / baseViewport.height),
    })
    const preferredRatio = window.matchMedia('(min-width: 768px)').matches
      ? Math.max(2, window.devicePixelRatio || 1)
      : window.devicePixelRatio || 1
    const pixelRatio = Math.max(
      0.1,
      Math.min(preferredRatio, 2, 8192 / viewport.width, 8192 / viewport.height),
    )
    const target = canvas.value
    target.width = Math.ceil(viewport.width * pixelRatio)
    target.height = Math.ceil(viewport.height * pixelRatio)
    target.style.width = `${viewport.width}px`
    target.style.height = `${viewport.height}px`

    const task = page.render({
      canvasContext: target.getContext('2d'),
      viewport,
      transform: pixelRatio === 1 ? undefined : [pixelRatio, 0, 0, pixelRatio, 0, 0],
    })
    renderTask = task
    try {
      await task.promise
    } finally {
      if (renderTask === task) renderTask = null
    }
    if (sequence === renderSequence) error.value = ''
  } catch (reason) {
    if (sequence === renderSequence && reason?.name !== 'RenderingCancelledException') {
      error.value = reason?.message || 'PDF 页面渲染失败'
    }
  }
}

async function loadPdf(blob) {
  const sequence = ++loadSequence
  renderSequence += 1
  renderTask?.cancel()
  loadingTask?.destroy()
  documentRef.value = null
  error.value = ''
  loading.value = true
  pageNumber.value = 1
  pageCount.value = 0

  try {
    loadingTask = getDocument({
      data: new Uint8Array(await blob.arrayBuffer()),
      useSystemFonts: true,
    })
    const pdf = await loadingTask.promise
    if (sequence !== loadSequence) {
      await pdf.destroy()
      return
    }
    documentRef.value = pdf
    pageCount.value = pdf.numPages
    loading.value = false
    await nextTick()
    await renderPage()
  } catch (reason) {
    if (sequence === loadSequence) {
      loading.value = false
      error.value = reason?.message || 'PDF 文件读取失败'
    }
  }
}

function changePage(delta) {
  pageNumber.value = Math.max(1, Math.min(pageCount.value, pageNumber.value + delta))
}

watch(() => props.blob, loadPdf, { immediate: true })
watch(pageNumber, () => {
  if (documentRef.value) renderPage()
})

onMounted(() => {
  resizeObserver = new ResizeObserver(() => {
    if (documentRef.value) renderPage()
  })
  resizeObserver.observe(container.value)
})

onBeforeUnmount(() => {
  loadSequence += 1
  renderSequence += 1
  resizeObserver?.disconnect()
  renderTask?.cancel()
  loadingTask?.destroy()
})
</script>

<template>
  <div class="archive-pdf-viewer" :aria-label="`PDF 预览：${name}`">
    <div v-if="pageCount" class="archive-pdf-toolbar">
      <div class="archive-pdf-page-controls">
        <button
          type="button"
          title="上一页"
          aria-label="上一页"
          :disabled="pageNumber <= 1"
          @click="changePage(-1)"
        >
          <ChevronLeft :size="18" />
        </button>
        <span aria-live="polite">{{ pageNumber }} / {{ pageCount }}</span>
        <button
          type="button"
          title="下一页"
          aria-label="下一页"
          :disabled="pageNumber >= pageCount"
          @click="changePage(1)"
        >
          <ChevronRight :size="18" />
        </button>
      </div>
    </div>
    <div ref="container" class="archive-pdf-page" :aria-busy="loading">
      <p v-if="loading" role="status">正在读取 PDF...</p>
      <p v-else-if="error" role="alert">{{ error }}</p>
      <canvas
        v-show="pageCount && !error"
        ref="canvas"
        role="img"
        :aria-label="`${name} 第 ${pageNumber} 页`"
      />
    </div>
  </div>
</template>

<style scoped>
.archive-pdf-viewer {
  display: flex;
  width: 100%;
  height: 100%;
  min-height: 0;
  flex-direction: column;
}

.archive-pdf-toolbar {
  display: flex;
  min-height: 46px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  border-bottom: 1px solid #e2e8f0;
  background: #fff;
  color: #334155;
}

.archive-pdf-page-controls {
  display: flex;
  align-items: center;
  gap: 7px;
}

.archive-pdf-page-controls span {
  min-width: 44px;
  font-size: 12px;
  text-align: center;
  font-variant-numeric: tabular-nums;
}

.archive-pdf-page-controls button {
  display: grid;
  width: 36px;
  height: 36px;
  place-items: center;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #334155;
}

.archive-pdf-page-controls button:hover:not(:disabled) {
  background: #eff6ff;
}

.archive-pdf-page-controls button:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 2px;
}

.archive-pdf-page-controls button:disabled {
  color: #94a3b8;
}

.archive-pdf-page {
  display: grid;
  min-width: 0;
  min-height: 0;
  flex: 1;
  place-items: center;
  overflow: hidden;
  padding: 16px;
  text-align: center;
}

.archive-pdf-page canvas {
  display: block;
  max-width: 100%;
  max-height: 100%;
  background: #fff;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.28);
}

.archive-pdf-page p {
  margin: 22px auto;
  color: #cbd5e1;
  font-size: 13px;
}

@media (max-width: 767px) {
  .archive-pdf-page {
    padding: 8px;
  }
}
</style>
