<script setup>
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js'
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { FileQuestion, X } from 'lucide-vue-next'

const loadArchivePdfPreview = () => import('./ArchivePdfPreview.vue')
const ArchivePdfPreview = defineAsyncComponent(loadArchivePdfPreview)

const props = defineProps({
  open: { type: Boolean, default: false },
  asset: { type: Object, default: null },
})
const emit = defineEmits(['close'])

const dialogRef = ref(null)
const closeButtonRef = ref(null)
const objectUrl = shallowRef('')
const textContent = shallowRef('')
const loading = shallowRef(false)
const error = shallowRef('')
const pdfPageWidth = ref(0)

let loadSequence = 0
let previousFocus = null
let previousBodyOverflow = ''
let bodyLocked = false

const name = computed(() => String(props.asset?.name || '产品资料'))
const blob = computed(() => props.asset?.blob instanceof Blob ? props.asset.blob : null)
const assetLoading = computed(() => props.asset?.loading === true)
const assetError = computed(() => String(props.asset?.error || '').trim())
const declaredType = computed(() => String(blob.value?.type || '').split(';', 1)[0].toLowerCase())
const extension = computed(() => name.value.toLowerCase().match(/\.([^.]+)$/)?.[1] || '')
const kind = computed(() => {
  if (declaredType.value === 'application/pdf' || extension.value === 'pdf') return 'pdf'
  if (
    declaredType.value.startsWith('image/')
    || ['avif', 'bmp', 'gif', 'jpeg', 'jpg', 'png', 'svg', 'webp'].includes(extension.value)
  ) return 'image'
  if (declaredType.value.startsWith('text/') || extension.value === 'txt') return 'text'
  return 'unsupported'
})

function releaseObjectUrl() {
  if (objectUrl.value) URL.revokeObjectURL(objectUrl.value)
  objectUrl.value = ''
}

async function loadAsset() {
  const sequence = ++loadSequence
  releaseObjectUrl()
  textContent.value = ''
  error.value = ''
  pdfPageWidth.value = 0
  if (!props.open || !blob.value) return

  loading.value = kind.value === 'text'
  try {
    if (kind.value === 'image') objectUrl.value = URL.createObjectURL(blob.value)
    if (kind.value === 'text') textContent.value = await blob.value.text()
  } catch (reason) {
    if (sequence === loadSequence) error.value = reason?.message || '文件读取失败'
  } finally {
    if (sequence === loadSequence) loading.value = false
  }
}

function close() {
  emit('close')
}

function handleKeydown(event) {
  if (!props.open) return
  if (event.key === 'Escape') {
    event.preventDefault()
    event.stopImmediatePropagation()
    close()
    return
  }
  if (event.key !== 'Tab') return

  const focusable = [...(dialogRef.value?.querySelectorAll('button:not(:disabled), a[href]') || [])]
  if (!focusable.length) return
  const first = focusable[0]
  const last = focusable[focusable.length - 1]
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}

watch(
  [() => props.open, () => props.asset],
  ([open]) => {
    if (open && !bodyLocked) {
      previousFocus = document.activeElement
      previousBodyOverflow = document.body.style.overflow
      document.body.style.overflow = 'hidden'
      bodyLocked = true
      nextTick(() => closeButtonRef.value?.focus())
    } else if (!open && bodyLocked) {
      loadSequence += 1
      releaseObjectUrl()
      textContent.value = ''
      error.value = ''
      loading.value = false
      document.body.style.overflow = previousBodyOverflow
      bodyLocked = false
      const focusTarget = previousFocus
      previousFocus = null
      nextTick(() => focusTarget?.isConnected && focusTarget.focus?.())
    }
    if (open && kind.value === 'pdf') void loadArchivePdfPreview()
    loadAsset()
  },
  { immediate: true },
)

document.addEventListener('keydown', handleKeydown, true)

onBeforeUnmount(() => {
  loadSequence += 1
  releaseObjectUrl()
  document.removeEventListener('keydown', handleKeydown, true)
  if (bodyLocked) document.body.style.overflow = previousBodyOverflow
})
</script>

<template>
  <Teleport to="body">
    <Transition name="archive-preview">
      <div v-if="open" class="archive-preview-layer" v-backdrop-dismiss="close">
        <section
          ref="dialogRef"
          class="archive-preview-dialog"
          :class="{ 'archive-preview-dialog--pdf': kind === 'pdf' }"
          :style="kind === 'pdf' && pdfPageWidth ? { '--pdf-page-width': `${pdfPageWidth}px` } : null"
          role="dialog"
          aria-modal="true"
          aria-labelledby="archive-asset-preview-title"
          data-testid="archive-asset-preview-dialog"
        >
          <header>
            <div>
              <h2 id="archive-asset-preview-title">文件预览</h2>
            </div>
            <div class="archive-preview-actions">
              <button
                ref="closeButtonRef"
                type="button"
                title="关闭预览"
                aria-label="关闭预览"
                @click="close"
              >
                <X :size="20" />
              </button>
            </div>
          </header>

          <div class="archive-preview-body" :class="{ 'is-pdf': kind === 'pdf' }" :aria-busy="loading || assetLoading">
            <p v-if="assetLoading || loading" class="archive-preview-status" role="status">正在读取文件...</p>
            <div v-else-if="assetError || error" class="archive-preview-status archive-preview-error" role="alert">
              <FileQuestion :size="32" />
              <strong>文件读取失败</strong>
              <span>{{ assetError || error }}</span>
            </div>
            <img v-else-if="objectUrl && kind === 'image'" :src="objectUrl" :alt="name" />
            <ArchivePdfPreview
              v-else-if="blob && kind === 'pdf'"
              :blob="blob"
              :name="name"
              @page-width="pdfPageWidth = $event"
            />
            <pre v-else-if="kind === 'text'">{{ textContent }}</pre>
            <div v-else class="archive-preview-status">
              <FileQuestion :size="32" />
              <strong>该格式暂不支持在线预览</strong>
            </div>
          </div>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.archive-preview-layer {
  position: fixed;
  inset: 0;
  z-index: var(--mall-asset-preview-layer, 4000);
  display: grid;
  place-items: center;
  padding: 20px;
  background: rgba(2, 6, 23, 0.78);
}

.archive-preview-dialog {
  display: flex;
  width: min(1180px, calc(100vw - 40px));
  height: min(90vh, 860px);
  flex-direction: column;
  overflow: hidden;
  border: 1px solid rgba(255, 255, 255, 0.16);
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 24px 64px rgba(2, 6, 23, 0.36);
}

.archive-preview-dialog > header {
  display: flex;
  min-height: 58px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  border-bottom: 1px solid #e2e8f0;
  padding: 8px 14px 8px 18px;
}

.archive-preview-dialog header > div:first-child {
  min-width: 0;
}

.archive-preview-dialog h2 {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  margin: 0;
  color: #0f172a;
  font-size: 14px;
}

.archive-preview-actions {
  display: flex;
  flex: 0 0 auto;
  gap: 4px;
}

.archive-preview-actions button {
  display: grid;
  width: 40px;
  height: 40px;
  place-items: center;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #475569;
}

.archive-preview-actions button:hover {
  background: #f1f5f9;
  color: #0f172a;
}

.archive-preview-actions button:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 2px;
}

.archive-preview-body {
  display: grid;
  min-height: 0;
  flex: 1;
  place-items: center;
  overflow: auto;
  padding: 18px;
  background: #111827;
}

.archive-preview-body.is-pdf {
  overflow: hidden;
  padding: 0;
}

.archive-preview-body > img {
  display: block;
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
}

.archive-preview-body > pre {
  box-sizing: border-box;
  width: min(920px, 100%);
  max-height: 100%;
  margin: 0;
  overflow: auto;
  border-radius: 6px;
  background: #fff;
  padding: 20px;
  color: #1e293b;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 13px;
  line-height: 1.7;
  white-space: pre-wrap;
}

.archive-preview-status {
  display: flex;
  max-width: 460px;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  margin: 0;
  color: #cbd5e1;
  font-size: 12px;
  line-height: 1.6;
  text-align: center;
}

.archive-preview-status strong {
  color: #fff;
  font-size: 14px;
}

.archive-preview-error span {
  color: #fecaca;
}

.archive-preview-enter-active,
.archive-preview-leave-active {
  transition: opacity 0.16s ease;
}

.archive-preview-enter-active .archive-preview-dialog,
.archive-preview-leave-active .archive-preview-dialog {
  transition: transform 0.16s ease;
}

.archive-preview-enter-from,
.archive-preview-leave-to {
  opacity: 0;
}

.archive-preview-enter-from .archive-preview-dialog,
.archive-preview-leave-to .archive-preview-dialog {
  transform: scale(0.98);
}

@media (min-width: 768px) {
  .archive-preview-dialog--pdf {
    width: min(1180px, calc(100vw - 40px), max(280px, calc(var(--pdf-page-width, 1148px) + 34px)));
  }
}

@media (max-width: 767px) {
  .archive-preview-layer {
    padding: 0;
  }

  .archive-preview-dialog {
    width: 100vw;
    height: 100dvh;
    max-height: none;
    border: 0;
    border-radius: 0;
  }

  .archive-preview-dialog > header {
    padding-left: 14px;
  }

  .archive-preview-body {
    padding: 10px;
  }

  .archive-preview-body.is-pdf {
    padding: 0;
  }

  .archive-preview-actions button {
    width: 44px;
    height: 44px;
  }
}
</style>
