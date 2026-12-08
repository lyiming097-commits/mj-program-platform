<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Image, LoaderCircle, Trash2, Upload } from 'lucide-vue-next'
import api from '../../api'
import FileDropZone from '../FileDropZone.vue'
import { CLASSROOM_DESIGN_DOCUMENT_TYPES, normalizeClassroomDesignDocuments } from '../../utils/classroomDesignDocuments'

const props = defineProps({
  roomName: { type: String, default: '' },
  sharedTemplate: { type: Boolean, default: false },
  modelValue: { type: Object, default: () => ({}) },
  readonly: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue'])
const activeType = ref(null)
const visible = ref(false)
const uploading = ref(false)
const removing = ref(false)
const uploadProgress = ref('')
const errorMessage = ref('')
const documents = computed(() => normalizeClassroomDesignDocuments(props.modelValue))
const files = computed(() => documents.value[activeType.value?.key] || [])
const busy = computed(() => uploading.value || removing.value)
const acceptedImages = 'image/jpeg,image/png,image/webp'
const contextName = computed(() => props.sharedTemplate ? '模板' : props.roomName)

function open(type) {
  if (!contextName.value || busy.value) return
  activeType.value = type
  errorMessage.value = ''
  visible.value = true
}

function updateFiles(next) {
  emit('update:modelValue', { ...documents.value, [activeType.value.key]: next })
}

async function uploadFiles(selected) {
  if (props.readonly || busy.value || !contextName.value) return
  const images = Array.from(selected || [])
  if (!images.length) return
  if (images.some(file => !acceptedImages.split(',').includes(file.type))) {
    errorMessage.value = '请选择 JPG、PNG 或 WebP 图片'
    return
  }
  if (images.some(file => file.size > 30 * 1024 * 1024)) {
    errorMessage.value = '单张图片不能超过 30MB'
    return
  }
  errorMessage.value = ''
  uploading.value = true
  try {
    for (const [index, image] of images.entries()) {
      uploadProgress.value = `正在上传 ${index + 1}/${images.length}：${image.name}`
      const form = new FormData()
      form.append('file', image)
      const response = await api.post('/upload/product-file', form)
      if (!response.data?.url) throw new Error('图片上传失败，请重试')
      updateFiles([...files.value, {
        name: response.data.filename || image.name,
        url: response.data.url,
        size: response.data.size || image.size,
      }])
    }
    ElMessage.success(props.sharedTemplate ? '图片已添加到模板' : '图片已添加到方案')
  } catch (error) {
    errorMessage.value = error.response?.data?.message || error.message || '图片上传失败，请重新上传'
  } finally {
    uploading.value = false
    uploadProgress.value = ''
  }
}

async function removeFile(index) {
  if (props.readonly || busy.value) return
  removing.value = true
  try {
    await ElMessageBox.confirm(props.sharedTemplate
      ? '将此图片从当前模板移除？所有教室将不再显示此图片，已复制的模板和方案不受影响。'
      : '将此图片从当前教室移除？已保存的版本和其它教室不受影响。', '移除图片', {
      confirmButtonText: '移除', cancelButtonText: '取消', type: 'warning',
      modalClass: 'classroom-design-confirm-overlay',
    })
    // Versions, copied rooms and templates can reference the same upload.
    // Remove only this reference; never delete the underlying shared file.
    updateFiles(files.value.filter((_, position) => position !== index))
  } catch {
    // Cancel keeps the existing images.
  } finally {
    removing.value = false
  }
}

function beforeClose(done) {
  if (!busy.value) done()
}
function preventUnload(event) {
  if (!busy.value) return
  event.preventDefault()
  event.returnValue = ''
}
window.addEventListener('beforeunload', preventUnload)
onBeforeUnmount(() => window.removeEventListener('beforeunload', preventUnload))
defineExpose({ isBusy: () => busy.value })
</script>

<template>
  <div class="classroom-design-actions" role="group" :aria-label="sharedTemplate ? '模板图纸' : '教室图纸'">
    <el-button
      v-for="type in CLASSROOM_DESIGN_DOCUMENT_TYPES" :key="type.key"
      size="small" plain :disabled="!contextName || busy"
      :aria-label="type.label" :title="contextName ? `${contextName} · ${type.label}` : '请先展开一个教室'"
      @click="open(type)"
    >
      {{ type.label }}
      <span v-if="documents[type.key].length" class="classroom-design-count">{{ documents[type.key].length }}</span>
    </el-button>
  </div>
  <el-dialog
    v-model="visible" :title="`${contextName} · ${activeType?.label || '教室图纸'}`"
    width="720px" class="modern-dialog classroom-design-dialog"
    append-to-body :z-index="3200" :before-close="beforeClose"
    :close-on-click-modal="!busy" :close-on-press-escape="!busy"
  >
    <section :aria-label="activeType?.label" :aria-busy="busy" class="classroom-design-content">
      <FileDropZone
        v-if="!readonly" :accept="acceptedImages" multiple :disabled="busy"
        :aria-label="sharedTemplate ? '上传模板图纸' : '上传教室图纸'" @files="uploadFiles"
      >
        <Upload :size="20" />
        <strong>上传图片</strong>
        <span>点击、拖拽或 Ctrl+V 粘贴；单张不超过 30MB</span>
      </FileDropZone>
      <div v-if="uploading" class="classroom-design-status" role="status">
        <LoaderCircle :size="16" class="classroom-design-spinner" />{{ uploadProgress }}
      </div>
      <p v-if="errorMessage" class="classroom-design-error" role="alert">{{ errorMessage }}</p>
      <div v-if="files.length" class="classroom-design-grid">
        <figure v-for="(file, index) in files" :key="`${file.url}-${index}`" class="classroom-design-image">
          <el-image
            :src="file.url" :alt="file.name" fit="contain"
            :preview-src-list="files.map(image => image.url)" :initial-index="index"
            :z-index="4000" preview-teleported hide-on-click-modal
            title="点击查看大图" tabindex="0" role="button"
            :aria-label="`预览${file.name}`" @keydown.enter.prevent="$event.currentTarget.querySelector('img')?.click()"
          >
            <template #error><span>图片加载失败</span></template>
          </el-image>
          <figcaption>
            <span :title="file.name">{{ file.name }}</span>
            <el-button v-if="!readonly" text type="danger" :disabled="busy" :aria-label="`移除${file.name}`" @click="removeFile(index)">
              <Trash2 :size="15" />
            </el-button>
          </figcaption>
        </figure>
      </div>
      <div v-else-if="!uploading" class="classroom-design-empty"><Image :size="28" /><span>暂无{{ activeType?.label }}{{ readonly ? '' : '，可上传多张图片' }}</span></div>
    </section>
    <template #footer>
      <div class="classroom-design-footer">
        <span>{{ readonly ? '点击图片查看大图' : sharedTemplate ? '图片由模板的所有教室共用，保存模板后保留' : '图片自动保留在工作草稿，保存方案后随版本保留' }}</span>
        <el-button :disabled="busy" @click="visible = false">关闭</el-button>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
:global(.classroom-design-confirm-overlay) { z-index: var(--mall-asset-preview-layer, 4000) !important; }
.classroom-design-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.classroom-design-actions :deep(.el-button) { margin: 0; font-size: 13px; font-weight: 500; }
.classroom-design-count { margin-left: 6px; color: var(--el-color-primary); font-size: 12px; }
.classroom-design-content { display: grid; gap: 16px; }
.classroom-design-content :deep(.file-drop-zone) { flex-wrap: wrap; padding: 12px; }
.classroom-design-content :deep(.file-drop-zone) span { color: var(--el-text-color-secondary); font-size: 12px; }
.classroom-design-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 12px; }
.classroom-design-image { margin: 0; overflow: hidden; border: 1px solid var(--el-border-color); border-radius: var(--el-border-radius-base); }
.classroom-design-image :deep(.el-image) { display: flex; width: 100%; height: 170px; align-items: center; justify-content: center; background: var(--el-fill-color-light); cursor: zoom-in; }
.classroom-design-image :deep(.el-image img) { width: 100%; height: 100%; }
.classroom-design-image figcaption { display: flex; align-items: center; min-height: 38px; gap: 8px; padding: 4px 10px; }
.classroom-design-image figcaption > span { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 13px; }
.classroom-design-image figcaption :deep(.el-button) { flex-shrink: 0; }
.classroom-design-empty { display: grid; justify-items: center; gap: 12px; padding: 32px 16px; color: var(--el-text-color-secondary); }
.classroom-design-status { display: flex; align-items: center; gap: 8px; color: var(--el-color-primary); font-size: 13px; }
.classroom-design-spinner { animation: classroom-design-spin 1s linear infinite; }
.classroom-design-error { margin: 0; color: var(--el-color-danger); font-size: 13px; }
.classroom-design-footer { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.classroom-design-footer > span { color: var(--el-text-color-secondary); font-size: 12px; text-align: left; }
@keyframes classroom-design-spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .classroom-design-spinner { animation: none; } }
</style>
