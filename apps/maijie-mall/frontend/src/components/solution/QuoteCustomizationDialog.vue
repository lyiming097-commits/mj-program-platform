<script setup>
import { reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Upload } from 'lucide-vue-next'
import api from '../../api'
import FileDropZone from '../FileDropZone.vue'
import { confirmDiscardChanges, stableSnapshot } from '../../utils/unsavedChanges'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  productName: { type: String, default: '' },
  value: { type: Object, default: null },
  saving: { type: Boolean, default: false },
  saveText: { type: String, default: '保存定制内容' },
})

const emit = defineEmits(['update:modelValue', 'save', 'clear'])
const uploading = ref(false)
const fileInput = ref(null)
const form = reactive({ content: '', attachments: [] })
const initialSnapshot = ref('')

function formSnapshot() {
  return stableSnapshot({
    content: form.content,
    attachments: form.attachments,
  })
}

function resetForm() {
  const value = props.value || {}
  form.content = String(value.content || '')
  form.attachments = Array.isArray(value.attachments)
    ? value.attachments.map(file => ({ ...file }))
    : []
  initialSnapshot.value = formSnapshot()
}

watch(
  () => props.modelValue,
  visible => {
    if (visible) resetForm()
  },
  { immediate: true },
)

watch(
  () => props.value,
  () => {
    if (props.modelValue) resetForm()
  },
  { deep: true },
)

function hasUnsavedChanges() {
  return formSnapshot() !== initialSnapshot.value
}

async function requestClose() {
  if (uploading.value || props.saving) return
  if (hasUnsavedChanges() && !(await confirmDiscardChanges())) return
  emit('update:modelValue', false)
}

async function beforeClose(done) {
  if (uploading.value || props.saving) return
  if (hasUnsavedChanges() && !(await confirmDiscardChanges())) return
  done()
}

function save() {
  const content = form.content.trim()
  if (!content) {
    ElMessage.warning('请填写定制内容')
    return
  }
  emit('save', {
    enabled: true,
    content,
    attachments: form.attachments.map(file => ({ ...file })),
  })
}

function clear() {
  emit('clear')
  emit('update:modelValue', false)
}

async function uploadFiles(files) {
  const selectedFiles = Array.from(files || [])
  if (!selectedFiles.length) return
  if (selectedFiles.some(file => file.size > 30 * 1024 * 1024)) {
    ElMessage.warning('单个附件不能超过 30MB')
    return
  }
  uploading.value = true
  try {
    for (const file of selectedFiles) {
      const formData = new FormData()
      formData.append('file', file)
      const res = await api.post('/upload/product-file', formData)
      form.attachments.push({
        name: res.data.filename || file.name,
        url: res.data.url,
        size: res.data.size || file.size,
      })
    }
    ElMessage.success('附件上传成功')
  } finally {
    uploading.value = false
  }
}

async function removeFile(index) {
  const [file] = form.attachments.splice(index, 1)
  if (!file?.url) return
  try {
    // DELETE requests are parsed as JSON by the API; multipart form data is
    // not reliably exposed through request.POST for this method.
    await api.delete('/upload/product-file', { data: { url: file.url } })
  } catch {}
}

function formatFileSize(value) {
  const size = Number(value) || 0
  if (size >= 1024 * 1024) return `${(size / 1024 / 1024).toFixed(1)} MB`
  if (size >= 1024) return `${Math.round(size / 1024)} KB`
  return size ? `${size} B` : ''
}

function isImageAttachment(file) {
  return String(file?.url || '').startsWith('data:image/')
    || [file?.name, file?.url].some(value => (
      /\.(png|jpe?g|gif|webp|bmp|svg|avif|heic|heif)$/.test(String(value || '').toLowerCase().split(/[?#]/)[0])
    ))
}
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    :title="`定制内容 - ${productName || '产品'}`"
    width="560px"
    class="quote-customization-dialog"
    append-to-body
    :z-index="2800"
    :close-on-click-modal="false"
    :before-close="beforeClose"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <el-form label-position="top">
      <el-form-item label="定制内容" required>
        <el-input
          v-model="form.content"
          type="textarea"
          :rows="5"
          maxlength="2000"
          show-word-limit
          placeholder="填写尺寸、材质、颜色、工艺、文字或其他定制要求"
        />
      </el-form-item>
      <el-form-item label="附件">
        <FileDropZone
          accept="image/*,.pdf,.doc,.docx,.xls,.xlsx"
          multiple
          :disabled="uploading"
          class="upload-entry"
          :class="{ 'is-uploading': uploading }"
          @files="uploadFiles"
        >
          <Upload :size="18" />
          <strong>上传附件</strong>
          <span>支持点击、拖拽或粘贴；单个文件不超过 30MB</span>
        </FileDropZone>
        <div v-if="form.attachments.length" class="customization-files">
          <div v-for="(file, index) in form.attachments" :key="`${file.url}-${index}`" class="customization-file">
            <el-image
              v-if="isImageAttachment(file)"
              class="customization-file-image"
              :src="file.url"
              :preview-src-list="[file.url]"
              :alt="file.name || '定制附件图片'"
              fit="cover"
              preview-teleported
              hide-on-click-modal
              title="点击查看大图"
            />
            <span v-else class="customization-file-type">文件</span>
            <a :href="file.url" target="_blank" rel="noopener">{{ file.name }}</a>
            <span>{{ formatFileSize(file.size) }}</span>
            <el-button link type="danger" @click="removeFile(index)">删除</el-button>
          </div>
        </div>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button v-if="value?.enabled" plain type="danger" @click="clear">取消定制</el-button>
      <el-button @click="requestClose">取消</el-button>
      <el-button type="primary" :loading="saving" :disabled="uploading" @click="save">{{ saveText }}</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.hidden-file-input { display: none; }
.upload-entry { display: flex; align-items: center; gap: 10px; }
.upload-entry span { color: #94a3b8; font-size: 12px; }
.customization-files { display: grid; width: 100%; gap: 7px; margin-top: 10px; }
.customization-file { display: grid; grid-template-columns: 48px minmax(0, 1fr) auto auto; align-items: center; gap: 10px; min-height: 56px; padding: 5px 9px; border: 1px solid #e2e8f0; border-radius: 6px; background: #f8fafc; }
.customization-file-image { width: 48px; height: 44px; border: 1px solid #e2e8f0; border-radius: 5px; cursor: zoom-in; }
.customization-file-type { display: inline-flex; width: 40px; height: 40px; align-items: center; justify-content: center; border-radius: 5px; color: #64748b; background: #e2e8f0; font-size: 11px; }
.customization-files a { overflow: hidden; color: #2563eb; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.customization-files span { color: #94a3b8; font-size: 11px; }
</style>

<style>
.quote-customization-dialog.el-dialog { overflow: hidden; border-radius: 8px; }
.quote-customization-dialog.el-dialog {
  max-height: calc(100vh - 32px);
  margin: 16px auto !important;
}
.quote-customization-dialog .el-dialog__header { margin: 0; padding: 16px 20px; border-bottom: 1px solid #e2e8f0; }
.quote-customization-dialog .el-dialog__body {
  max-height: calc(100vh - 190px);
  overflow-y: auto;
  padding: 18px 20px 8px;
}
.quote-customization-dialog .el-dialog__footer { padding: 12px 20px 16px; border-top: 1px solid #e2e8f0; }
</style>
