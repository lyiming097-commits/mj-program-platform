<script setup>
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Download, FileText, LoaderCircle, Trash2, Upload } from 'lucide-vue-next'
import api, { apiFetchRaw } from '../../api'
import FileDropZone from '../FileDropZone.vue'
import { WORD_ATTACHMENT_ACCEPT, WORD_ATTACHMENT_MAX_BYTES, WORD_DOCUMENT_TYPES, wordAttachmentsForType, wordAttachmentSize, wordDocumentType } from '../../utils/solutionWordAttachments'

const PdfPreview = defineAsyncComponent(() => import('../archive/ArchivePdfPreview.vue'))
const props = defineProps({
  modelValue: { type: Array, default: () => [] },
  documentType: { type: String, required: true, validator: value => WORD_DOCUMENT_TYPES.some(type => type.key === value) },
  objectId: { type: [String, Number], required: true },
  templateMode: { type: Boolean, default: false },
  sharedTemplate: { type: Boolean, default: false },
  roomName: { type: String, default: '' },
  productBusiness: { type: Boolean, default: false },
  readonly: { type: Boolean, default: false },
  prepareUpload: { type: Function, required: true },
})
const emit = defineEmits(['update:modelValue', 'busy-change'])
const visible = ref(false)
const triggerRef = ref(null)
const uploading = ref(false)
const removing = ref(false)
const progress = ref('')
const error = ref('')
const previewOpen = ref(false)
const previewFile = shallowRef(null)
const previewBlob = shallowRef(null)
const previewLoading = ref(false)
const previewError = ref('')
const downloadingId = ref('')
const uploadAvailability = ref('checking')
const documentLabel = computed(() => WORD_DOCUMENT_TYPES.find(type => type.key === props.documentType)?.label || '')
const files = computed(() => wordAttachmentsForType(props.modelValue, props.documentType))
const busy = computed(() => uploading.value || removing.value)
const contextKey = computed(() => `${props.templateMode}:${props.objectId}:${props.sharedTemplate ? 'template' : props.roomName}:${props.documentType}`)
const endpoint = computed(() => `/${props.templateMode ? 'solution-templates' : 'solutions'}/${props.objectId}/word-attachments`)
const title = computed(() => props.sharedTemplate ? `模板 · ${documentLabel.value}`
  : props.productBusiness ? documentLabel.value : `${props.roomName} · ${documentLabel.value}`)
let uploadController = null
let previewController = null
let downloadController = null
let capabilityController = null
let previewSequence = 0
let disposed = false

watch(busy, value => emit('busy-change', value), { flush: 'sync' })
watch(contextKey, () => {
  uploadController?.abort()
  previewController?.abort()
  downloadController?.abort()
  capabilityController?.abort()
  visible.value = false
  closePreview()
  error.value = ''
})
watch(() => props.readonly, value => {
  if (value) uploadController?.abort()
  else if (visible.value) checkUploadSupport()
})

async function checkUploadSupport() {
  capabilityController?.abort()
  const controller = new AbortController()
  capabilityController = controller
  uploadAvailability.value = 'checking'
  error.value = ''
  try {
    const response = await api.get(endpoint.value, {
      signal: controller.signal, timeout: 15000,
      // A previous backend has no capability GET; handle its 405 in this dialog.
      validateStatus: status => (status >= 200 && status < 300) || status === 405,
    })
    if (disposed || controller.signal.aborted) return
    uploadAvailability.value = response.data?.document_types?.includes(props.documentType)
      && (!props.sharedTemplate || response.data?.company_template_shared_attachments === true) ? 'ready' : 'unsupported'
  } catch (reason) {
    if (disposed || controller.signal.aborted) return
    uploadAvailability.value = reason.response?.status === 405 ? 'unsupported' : 'failed'
    if (uploadAvailability.value === 'failed') error.value = reason.response?.data?.message || '无法确认上传状态，请重试'
  }
}

function open() {
  if (busy.value) return
  if (!props.sharedTemplate && !props.roomName) {
    ElMessage.info(`请先选择一个教室，再查看${documentLabel.value}`)
    return
  }
  error.value = ''
  visible.value = true
  if (!props.readonly) checkUploadSupport()
}

async function uploadFiles(selected) {
  if (props.readonly || busy.value || (!props.sharedTemplate && !props.roomName) || uploadAvailability.value !== 'ready') return
  const selectedFiles = Array.from(selected || [])
  if (!selectedFiles.length) return
  if (selectedFiles.some(file => !/\.(doc|docx)$/i.test(file.name))) {
    error.value = '仅支持上传 .doc、.docx Word 文档'
    return
  }
  if (selectedFiles.some(file => !file.size || file.size > WORD_ATTACHMENT_MAX_BYTES)) {
    error.value = '每份 Word 文档须大于 0 且不超过 30MB'
    return
  }
  error.value = ''
  uploading.value = true
  const startedContext = contextKey.value
  uploadController = new AbortController()
  try {
    for (const [index, file] of selectedFiles.entries()) {
      progress.value = `正在上传 ${index + 1}/${selectedFiles.length}：${file.name}`
      const revision = await props.prepareUpload()
      if (disposed || startedContext !== contextKey.value || props.readonly || uploadController.signal.aborted) return
      const form = new FormData()
      form.append('file', file)
      form.append('_draft_revision', revision)
      form.append('document_type', props.documentType)
      const response = await api.post(endpoint.value, form, {
        signal: uploadController.signal,
        timeout: 120000,
        onUploadProgress: event => {
          if (event.total) progress.value = `正在上传 ${index + 1}/${selectedFiles.length}：${file.name}（${Math.round(event.loaded / event.total * 100)}%）`
        },
      })
      if (disposed || startedContext !== contextKey.value || props.readonly) return
      if (!response.data?.id) throw new Error('Word 附件上传失败，请重试')
      if (wordDocumentType(response.data) !== props.documentType) throw new Error('文档分类未保存，请刷新页面后重试')
      emit('update:modelValue', [...files.value, response.data])
      await nextTick()
    }
    ElMessage.success(`${documentLabel.value}已添加到工作草稿`)
  } catch (reason) {
    if (!disposed && reason.code !== 'ERR_CANCELED') error.value = reason.response?.data?.message || reason.message || '上传失败，请重试'
  } finally {
    uploading.value = false
    progress.value = ''
    uploadController = null
  }
}

async function removeFile(file) {
  if (props.readonly || busy.value) return
  removing.value = true
  const startedContext = contextKey.value
  try {
    const message = props.sharedTemplate
      ? `移除“${file.name}”？将从当前模板的${documentLabel.value}中移除，所有教室均不再显示，已复制的模板和方案不受影响。`
      : `移除“${file.name}”？仅从${props.productBusiness ? '当前方案' : '当前教室'}的${documentLabel.value}中移除，已保存的版本及其他教室不受影响。`
    await ElMessageBox.confirm(message, `移除${documentLabel.value}`, {
      confirmButtonText: '移除', cancelButtonText: '取消', type: 'warning',
      modalClass: 'solution-word-confirm-overlay',
    })
    if (!disposed && !props.readonly && startedContext === contextKey.value) emit('update:modelValue', files.value.filter(item => item.id !== file.id))
  } catch {
    // Cancellation preserves the reference and the shared immutable file.
  } finally { removing.value = false }
}

async function loadPreview(file = previewFile.value) {
  if (!file) return
  previewController?.abort()
  const sequence = ++previewSequence
  previewController = new AbortController()
  previewFile.value = file
  previewBlob.value = null
  previewError.value = ''
  previewLoading.value = true
  previewOpen.value = true
  try {
    const response = await apiFetchRaw(`/api/maijie-mall${endpoint.value}/${file.id}/preview`, { signal: previewController.signal }, null, { timeoutMs: 75000 })
    const blob = await response.blob()
    if (!disposed && sequence === previewSequence) previewBlob.value = blob
  } catch (reason) {
    if (!disposed && sequence === previewSequence && reason.name !== 'AbortError') previewError.value = reason.message || '预览失败，请重试或下载原文件'
  } finally {
    if (sequence === previewSequence) previewLoading.value = false
  }
}

function closePreview() {
  previewSequence += 1
  previewController?.abort()
  previewOpen.value = false
  previewBlob.value = null
  previewLoading.value = false
}

async function download(file) {
  if (!file || downloadingId.value) return
  downloadingId.value = file.id
  downloadController = new AbortController()
  try {
    const response = await apiFetchRaw(`/api/maijie-mall${endpoint.value}/${file.id}`, { signal: downloadController.signal }, null, { timeoutMs: 60000 })
    const blob = await response.blob()
    if (disposed || downloadController.signal.aborted) return
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = file.name
    document.body.appendChild(link)
    link.click()
    link.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch (reason) {
    if (!disposed && reason.name !== 'AbortError') ElMessage.error(reason.message || '下载失败，请重试')
  } finally { downloadingId.value = '' }
}

function beforeClose(done) { if (!busy.value && !previewOpen.value) done() }
function restoreTriggerFocus() { triggerRef.value?.$el?.focus() }
function preventUnload(event) {
  if (!busy.value) return
  event.preventDefault()
  event.returnValue = ''
}
window.addEventListener('beforeunload', preventUnload)
onBeforeUnmount(() => {
  disposed = true
  uploadController?.abort()
  previewController?.abort()
  downloadController?.abort()
  capabilityController?.abort()
  window.removeEventListener('beforeunload', preventUnload)
  emit('busy-change', false)
})
defineExpose({ isBusy: () => busy.value })
</script>

<template>
  <el-button ref="triggerRef" class="solution-word-trigger" size="small" plain :disabled="busy" :aria-label="documentLabel"
    :title="sharedTemplate || roomName ? title : '请先选择一个教室'" @click="open">
    {{ documentLabel }}<span v-if="files.length" class="solution-word-count">{{ files.length }}</span>
  </el-button>
  <el-dialog v-model="visible" :title="title" width="720px" append-to-body class="solution-word-dialog" :z-index="3200"
    :before-close="beforeClose" :show-close="!busy" :close-on-click-modal="!busy && !previewOpen"
    :close-on-press-escape="!busy && !previewOpen" @closed="restoreTriggerFocus">
    <section class="solution-word-content" :aria-label="`${documentLabel}列表`" :aria-busy="busy">
      <template v-if="!readonly">
        <p v-if="uploadAvailability === 'checking'" role="status">正在确认上传状态…</p>
        <p v-else-if="uploadAvailability === 'unsupported'" class="solution-word-hint" role="status">附件分类上传待发布后启用，已有文档可预览、下载和移除。</p>
        <el-button v-else-if="uploadAvailability === 'failed'" @click="checkUploadSupport">重试上传检查</el-button>
      </template>
      <FileDropZone v-if="!readonly && uploadAvailability === 'ready'" :accept="WORD_ATTACHMENT_ACCEPT" multiple reject-invalid-batch :disabled="busy"
        :aria-label="`上传${documentLabel}`" @files="uploadFiles" @rejected="error = '仅支持上传 .doc、.docx Word 文档'">
        <Upload :size="18" /><strong>上传 Word 文档</strong><small>仅 .doc / .docx，每份不超过 30MB</small>
      </FileDropZone>
      <p v-if="progress" class="solution-word-status" role="status" aria-live="polite"><LoaderCircle :size="16" class="word-loading" />{{ progress }}</p>
      <p v-if="error" class="solution-word-error" role="alert">{{ error }}</p>
      <ul v-if="files.length" class="solution-word-list">
        <li v-for="file in files" :key="file.id">
          <FileText :size="22" class="solution-word-icon" aria-hidden="true" />
          <div class="solution-word-file">
            <button type="button" class="solution-word-name" :disabled="busy" :title="file.name" :aria-label="`预览 ${file.name}`" @click="loadPreview(file)">{{ file.name }}</button>
            <span>{{ wordAttachmentSize(file.size) }}</span>
          </div>
          <div class="solution-word-actions">
            <el-button size="small" :disabled="busy" :aria-label="`预览 ${file.name}`" @click="loadPreview(file)">预览</el-button>
            <el-button size="small" :disabled="busy || Boolean(downloadingId)" :loading="downloadingId === file.id" :aria-label="`下载 ${file.name}`" @click="download(file)"><Download :size="14" />下载</el-button>
            <el-button v-if="!readonly" size="small" type="danger" plain :disabled="busy" :aria-label="`移除 ${file.name}`" @click="removeFile(file)"><Trash2 :size="14" />移除</el-button>
          </div>
        </li>
      </ul>
      <p v-else class="solution-word-empty">暂无{{ documentLabel }}{{ !readonly && uploadAvailability === 'ready' ? '，可上传 Word 文档' : '' }}</p>
      <p class="solution-word-hint">{{ readonly ? '当前为只读状态，可预览或下载附件。' : '附件随工作草稿自动保存，点击底部保存按钮后写入模板或方案版本。' }}</p>
    </section>
    <template #footer><el-button :disabled="busy" @click="visible = false">关闭</el-button></template>
  </el-dialog>
  <el-dialog :model-value="previewOpen" :title="`Word 预览 · ${previewFile?.name || ''}`" width="min(1180px, calc(100vw - 32px))"
    append-to-body class="solution-word-preview" :z-index="4000" top="4vh" destroy-on-close @update:model-value="value => { if (!value) closePreview() }">
    <div v-if="previewLoading" class="solution-word-preview-state" role="status"><LoaderCircle :size="26" class="word-loading" />正在生成 Word 预览…</div>
    <div v-else-if="previewError" class="solution-word-preview-state" role="alert"><strong>预览暂不可用</strong><p>{{ previewError }}</p><el-button @click="loadPreview()">重试预览</el-button></div>
    <PdfPreview v-else-if="previewBlob" :blob="previewBlob" :name="previewFile?.name" />
    <template #footer><el-button :disabled="Boolean(downloadingId)" :loading="Boolean(downloadingId)" @click="download(previewFile)"><Download :size="16" />下载 Word 原文件</el-button><el-button @click="closePreview">关闭预览</el-button></template>
  </el-dialog>
</template>

<style scoped>
.solution-word-trigger { margin: 0; font-size: 13px; font-weight: 500; }
.solution-word-count { margin-left: 5px; font-size: 12px; color: var(--el-color-primary); }
.solution-word-content { display: grid; gap: 12px; }
.solution-word-content p { margin: 0; }
.solution-word-status { display: flex; gap: 8px; align-items: center; color: var(--el-color-primary); overflow-wrap: anywhere; }
.solution-word-error { color: var(--el-color-danger); }
.solution-word-list { list-style: none; padding: 0; margin: 0; max-height: 45vh; overflow: auto; }
.solution-word-list li { display: flex; align-items: center; gap: 10px; padding: 12px 0; border-bottom: 1px solid var(--el-border-color-lighter); }
.solution-word-icon { flex: 0 0 auto; color: var(--el-color-primary); }
.solution-word-file { flex: 1; min-width: 0; display: grid; gap: 4px; }
.solution-word-file span, .solution-word-hint { font-size: 12px; color: var(--el-text-color-secondary); line-height: 1.6; }
.solution-word-name { padding: 0; border: 0; background: transparent; color: var(--el-color-primary); font: inherit; text-align: left; overflow-wrap: anywhere; cursor: pointer; }
.solution-word-name:hover { text-decoration: underline; }
.solution-word-name:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: 3px; }
.solution-word-actions { display: flex; gap: 6px; flex-wrap: wrap; }
.solution-word-actions .el-button { margin: 0; gap: 4px; }
.solution-word-empty { padding: 24px 0; text-align: center; color: var(--el-text-color-secondary); }
.solution-word-preview-state { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px; padding: 20px; text-align: center; color: var(--el-text-color-regular); }
.solution-word-preview-state p { margin: 0; }
.word-loading { animation: word-spin 1s linear infinite; }
@keyframes word-spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .word-loading { animation: none; } }
@media (max-width: 767px) {
  .solution-word-trigger { min-height: 40px; }
  .solution-word-list li { flex-wrap: wrap; }
  .solution-word-actions { width: 100%; padding-left: 32px; }
  .solution-word-actions .el-button { min-height: 40px; }
  .solution-word-content :deep(.file-drop-zone) { padding: 12px; flex-wrap: wrap; }
  .solution-word-content :deep(.file-drop-zone small) { flex-basis: 100%; text-align: center; }
}
</style>
<style>
.solution-word-dialog { --el-dialog-width: min(720px, calc(100vw - 24px)); max-width: calc(100vw - 24px); }
.solution-word-dialog .el-dialog__body { max-height: 65dvh; overflow: auto; }
.solution-word-confirm-overlay { z-index: 4200 !important; }
.solution-word-preview { display: flex; flex-direction: column; height: 92dvh; margin-bottom: 0; }
.solution-word-preview .el-dialog__header { flex-shrink: 0; overflow-wrap: anywhere; }
.solution-word-preview .el-dialog__body { display: flex; flex: 1; min-height: 0; padding: 0; overflow: hidden; }
.solution-word-preview .el-dialog__footer { flex-shrink: 0; }
@media (max-width: 767px) {
  .solution-word-dialog { margin-top: 8vh; }
  .solution-word-preview { width: 100vw !important; max-width: 100vw; height: 100dvh; margin-top: 0 !important; border-radius: 0; }
  .solution-word-preview .el-dialog__header { padding-right: 30px; }
  .solution-word-preview .el-dialog__footer .el-button { min-height: 40px; }
}
</style>
