<template>
  <el-dialog
    v-model="visible"
    title="裁剪图片（1:1）"
    width="700px"
    append-to-body
    :close-on-click-modal="false"
    :before-close="beforeClose"
    @opened="onOpened"
    @closed="onClosed"
  >
    <div class="crop-area">
      <img ref="imgRef" :src="previewUrl" alt="" />
    </div>
    <template #footer>
      <el-button @click="requestClose">取消</el-button>
      <el-button type="primary" :loading="uploading" @click="doUpload">确认裁剪并上传</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import Cropper from 'cropperjs'
import api from '../api'
import { confirmDiscardChanges } from '../utils/unsavedChanges'

const props = defineProps({
  modelValue: Boolean,
  productId: { type: Number, default: 0 },
})
const emit = defineEmits(['update:modelValue', 'uploaded'])

const visible = ref(false)
const previewUrl = ref('')
const cropper = ref(null)
const imgRef = ref(null)
const uploading = ref(false)
let fileObj = null

function hasUnsavedChanges() {
  return Boolean(fileObj && visible.value)
}

async function requestClose() {
  if (uploading.value) return
  if (hasUnsavedChanges() && !(await confirmDiscardChanges({
    message: '当前图片尚未裁剪并上传，退出后将不会保留。',
  }))) return
  visible.value = false
}

async function beforeClose(done) {
  if (uploading.value) return
  if (hasUnsavedChanges() && !(await confirmDiscardChanges({
    message: '当前图片尚未裁剪并上传，退出后将不会保留。',
  }))) return
  done()
}

watch(() => props.modelValue, (v) => { visible.value = v })
watch(visible, (v) => { emit('update:modelValue', v) })

function open(file) {
  fileObj = file
  previewUrl.value = URL.createObjectURL(file)
  visible.value = true
}

function onOpened() {
  if (!imgRef.value) return
  cropper.value = new Cropper(imgRef.value, {
    aspectRatio: 1,
    viewMode: 1,
    autoCropArea: 1,
    responsive: true,
    guides: true,
    background: true,
    movable: true,
    rotatable: false,
    scalable: true,
    zoomable: true,
    zoomOnTouch: true,
    zoomOnWheel: true,
  })
}

function onClosed() {
  if (cropper.value) {
    cropper.value.destroy()
    cropper.value = null
  }
  if (previewUrl.value) {
    URL.revokeObjectURL(previewUrl.value)
    previewUrl.value = ''
  }
  fileObj = null
}

async function doUpload() {
  if (!cropper.value || !fileObj) {
    ElMessage.warning('请先选择图片')
    return
  }
  // cropperjs v2 returns data directly, round manually
  const data = cropper.value.getData()
  const form = new FormData()
  form.append('file', fileObj)
  form.append('product_id', props.productId)
  form.append('crop_x', Math.round(data.x))
  form.append('crop_y', Math.round(data.y))
  form.append('crop_size', Math.round(data.width))

  uploading.value = true
  try {
    // Do NOT set Content-Type for multipart — browser sets boundary automatically
    const res = await api.post('/upload/product-image', form)
    emit('uploaded', res.data)
    ElMessage.success('图片上传成功')
    visible.value = false
  } catch (e) {
    console.error('Upload error:', e)
    ElMessage.error('上传失败: ' + (e?.response?.data?.detail || '请重试'))
  } finally {
    uploading.value = false
  }
}

defineExpose({ open })
</script>

<style scoped>
.crop-area { min-height: 400px; background: #1e1e1e; border-radius: 8px; overflow: hidden; }
.crop-area img { display: block; max-width: 100%; max-height: 520px; margin: 0 auto; }
</style>

<style>
/* Cropper global styles (unscoped) */
.cropper-container { direction: ltr; font-size: 0; line-height: 0; position: relative; touch-action: none; user-select: none; }
.cropper-container img { display: block; min-width: 0 !important; max-width: none !important; min-height: 0 !important; max-height: none !important; width: 100%; height: 100%; image-orientation: 0deg; }
.cropper-canvas, .cropper-drag-box, .cropper-crop-box, .cropper-modal { position: absolute; top: 0; right: 0; bottom: 0; left: 0; }
.cropper-drag-box { background-color: #fff; opacity: 0; }
.cropper-modal { background-color: #000; opacity: 0.5; }
.cropper-view-box { display: block; height: 100%; outline: 1px solid #dbeafe; outline-color: rgba(128,208,199,0.75); overflow: hidden; width: 100%; }
.cropper-dashed { border: 0 dashed #eee; display: block; opacity: 0.5; position: absolute; }
.cropper-dashed.dashed-h { border-bottom-width: 1px; border-top-width: 1px; height: 33.3333%; left: 0; top: 33.3333%; width: 100%; }
.cropper-dashed.dashed-v { border-left-width: 1px; border-right-width: 1px; height: 100%; left: 33.3333%; top: 0; width: 33.3333%; }
.cropper-center { display: block; height: 0; left: 50%; opacity: 0.75; position: absolute; top: 50%; width: 0; }
.cropper-center::before, .cropper-center::after { background-color: #eee; content: ' '; display: block; position: absolute; }
.cropper-center::before { height: 1px; left: -3px; top: 0; width: 7px; }
.cropper-center::after { height: 7px; left: 0; top: -3px; width: 1px; }
.cropper-face, .cropper-line, .cropper-point { display: block; height: 100%; opacity: 0.1; position: absolute; width: 100%; }
.cropper-face { background-color: #fff; left: 0; top: 0; }
.cropper-line { background-color: #dbeafe; }
.cropper-line.line-e { cursor: ew-resize; right: -3px; top: 0; width: 5px; }
.cropper-line.line-n { cursor: ns-resize; height: 5px; left: 0; top: -3px; }
.cropper-line.line-w { cursor: ew-resize; left: -3px; top: 0; width: 5px; }
.cropper-line.line-s { bottom: -3px; cursor: ns-resize; height: 5px; left: 0; }
.cropper-point { background-color: #dbeafe; height: 5px; opacity: 0.75; width: 5px; }
.cropper-point.point-e { cursor: ew-resize; margin-top: -3px; right: -3px; top: 50%; }
.cropper-point.point-n { cursor: ns-resize; left: 50%; margin-left: -3px; top: -3px; }
.cropper-point.point-w { cursor: ew-resize; left: -3px; margin-top: -3px; top: 50%; }
.cropper-point.point-s { bottom: -3px; cursor: s-resize; left: 50%; margin-left: -3px; }
.cropper-point.point-ne { cursor: nesw-resize; right: -3px; top: -3px; }
.cropper-point.point-nw { cursor: nwse-resize; left: -3px; top: -3px; }
.cropper-point.point-sw { bottom: -3px; cursor: nesw-resize; left: -3px; }
.cropper-point.point-se { bottom: -3px; cursor: nwse-resize; height: 20px; opacity: 1; right: -3px; width: 20px; }
.cropper-point.point-se::before { background-color: #dbeafe; bottom: -50%; content: ' '; display: block; height: 200%; opacity: 0; position: absolute; right: -50%; width: 200%; }
.cropper-invisible { opacity: 0; }
.cropper-bg { background-image: url('data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAABAAAAAQAQMAAAAlPW0iAAAAA3NCSVQICAjb4U/gAAAABlBMVEXMzMz////TjRV2AAAACXBIWXMAAArrAAAK6wGCiw1aAAAAHHRFWHRTb2Z0d2FyZQBBZG9iZSBGaXJld29ya3MgQ1M26LyyjAAAABFJREFUCJlj+M/AgBVhF/0PAH6/D/HkDxOGAAAAAElFTkSuQmCC'); }
.cropper-hide { display: block; height: 0; position: absolute; width: 0; }
.cropper-hidden { display: none !important; }
.cropper-move { cursor: move; }
.cropper-crop { cursor: crosshair; }
.cropper-disabled .cropper-drag-box, .cropper-disabled .cropper-face, .cropper-disabled .cropper-line, .cropper-disabled .cropper-point { cursor: not-allowed; }
</style>
