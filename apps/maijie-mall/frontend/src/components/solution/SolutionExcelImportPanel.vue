<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useMediaQuery } from '@vueuse/core'
import { ElMessage } from 'element-plus'
import { Upload } from 'lucide-vue-next'
import FileDropZone from '../FileDropZone.vue'
import { useAuthStore } from '../../stores/auth'

const authStore = useAuthStore()

const props = defineProps({
  modelValue: { type: Object, default: null },
  businessType: { type: String, default: 'project' },
  importMode: { type: String, default: 'match' },
  allowDirectImport: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  overlayHint: { type: String, default: '文件会自动填入当前方案' },
  fileDescription: { type: String, default: '' },
  formatHint: { type: String, default: '' },
})

const emit = defineEmits(['update:modelValue', 'update:importMode', 'download-template'])
const dragging = ref(false)
const isDesktop = useMediaQuery('(min-width: 768px)')
const panelRef = ref(null)
let eventTarget = null

function formatFileSize(value) {
  const bytes = Number(value) || 0
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function selectFile(files) {
  if (props.disabled) return
  const file = Array.from(files || [])[0]
  if (!file) return
  if (!String(file.name || '').toLowerCase().endsWith('.xlsx')) {
    ElMessage.warning('当前仅支持 .xlsx 文件，请使用标准 Excel 模板')
    return
  }
  if (file.size > 200 * 1024 * 1024) {
    ElMessage.warning('Excel 文件不能超过 200MB')
    return
  }
  emit('update:modelValue', file)
}

function isFileDrag(event) {
  if (props.disabled) return false
  return Array.from(event?.dataTransfer?.types || [])
    .some(type => String(type).toLowerCase() === 'files')
}

function isInsideDropZone(event) {
  const target = event?.target
  return typeof target?.closest === 'function' && Boolean(target.closest('.file-drop-zone'))
}

function onDragEnter(event) {
  event.preventDefault()
  if (isFileDrag(event)) dragging.value = true
}

function onDragOver(event) {
  event.preventDefault()
  if (isFileDrag(event)) dragging.value = true
}

function onDragLeave(event) {
  if (!event.currentTarget?.contains?.(event.relatedTarget)) dragging.value = false
}

function onDrop(event) {
  event.preventDefault()
  dragging.value = false
  if (props.disabled) return
  if (isInsideDropZone(event)) return
  const files = event?.dataTransfer?.files
  if (files?.length) selectFile(files)
}

function clipboardFiles(event) {
  const clipboard = event?.clipboardData
  if (!clipboard) return []
  const directFiles = Array.from(clipboard.files || [])
  if (directFiles.length) return directFiles
  return Array.from(clipboard.items || [])
    .filter(item => item.kind === 'file')
    .map(item => item.getAsFile?.())
    .filter(Boolean)
}

function onPaste(event) {
  if (props.disabled || isInsideDropZone(event)) return
  const files = clipboardFiles(event)
  if (!files.length) return
  event.preventDefault()
  selectFile(files)
}

onMounted(() => {
  eventTarget = panelRef.value?.closest(
    '.solution-create-dialog-shell, .project-create-dialog-shell, .solution-import-dialog-body, .temp-product-batch-dialog, .template-create-dialog',
  ) || panelRef.value
  eventTarget?.addEventListener('dragenter', onDragEnter, true)
  eventTarget?.addEventListener('dragover', onDragOver, true)
  eventTarget?.addEventListener('dragleave', onDragLeave, true)
  eventTarget?.addEventListener('drop', onDrop, true)
  eventTarget?.addEventListener('paste', onPaste, true)
})

onBeforeUnmount(() => {
  eventTarget?.removeEventListener('dragenter', onDragEnter, true)
  eventTarget?.removeEventListener('dragover', onDragOver, true)
  eventTarget?.removeEventListener('dragleave', onDragLeave, true)
  eventTarget?.removeEventListener('drop', onDrop, true)
  eventTarget?.removeEventListener('paste', onPaste, true)
  eventTarget = null
})
</script>

<template>
  <div
    ref="panelRef"
    class="solution-excel-import-panel"
  >
    <div v-if="allowDirectImport" class="solution-excel-import-mode">
      <span class="solution-excel-import-mode-label">导入模式</span>
      <el-radio-group
        :model-value="importMode"
        size="small"
        :disabled="disabled"
        aria-label="方案 Excel 导入模式"
        @update:model-value="emit('update:importMode', $event)"
      >
        <el-radio-button value="match">匹配商品</el-radio-button>
        <el-radio-button value="direct">直接录入</el-radio-button>
      </el-radio-group>
      <small class="solution-excel-import-mode-note">
        {{ importMode === 'direct' ? '不匹配商品，按 Excel 内容直接生成方案行' : '先按产品名称匹配，未命中再按型号匹配' }}
      </small>
    </div>
    <div class="solution-excel-import-item">
      <div class="solution-excel-import-label">
        <span class="solution-excel-field-name"><i aria-hidden="true">*</i>Excel 文件</span>
        <el-button
          type="primary"
          plain
          size="small"
          native-type="button"
          :disabled="disabled"
          class="solution-excel-template-button"
          data-ai-action="solution.excel-template.download"
          @click="emit('download-template')"
        >
          下载模板
        </el-button>
      </div>
      <FileDropZone
        accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        :disabled="disabled"
        class="solution-excel-import-drop"
        @files="selectFile"
      >
        <span class="solution-excel-import-icon">XLSX</span>
        <span class="solution-excel-import-copy">
          <strong>{{ modelValue ? modelValue.name : '选择/拖入 Excel' }}</strong>
          <small>{{ fileDescription || (businessType === 'product' ? '产品销售：产品清单' : '项目销售：每个教室一个工作表') }}</small>
        </span>
      </FileDropZone>
      <div v-if="modelValue" class="solution-excel-file-meta" aria-live="polite">
        <span>{{ formatFileSize(modelValue.size) }}</span>
        <el-button
          link
          type="danger"
          native-type="button"
          :disabled="disabled"
          aria-label="移除已选择的 Excel 文件"
          @click="emit('update:modelValue', null)"
        >
          移除
        </el-button>
      </div>
      <p class="solution-excel-import-hint">
        {{ formatHint || (importMode === 'direct'
          ? '直接录入模式不会匹配商城商品，按 Excel 中填写的名称、型号、参数和报价录入；A1 按核价权限处理。'
          : isDesktop
            ? '先按产品名称匹配，未命中再按型号匹配；同名多项用型号区分。仍无法唯一匹配的设备自动创建为临时产品并加入清单，无需再次导入。匹配产品的 A1 单价、推荐出厂价使用库中价格，业务员报价优先采用 Excel，未填写时使用库中默认价；自动创建的临时产品保留 Excel 资料与报价。'
            : '先按名称、再按型号匹配；未命中自动创建临时产品，保留 Excel 资料和报价。业务员报价优先用 Excel，未填用库中默认价。') }}
      </p>
      <p v-if="!authStore.hasPermission('solution.a1.edit')" class="solution-excel-import-hint">当前无 A1 核价权限，Excel 手填 A1 不作为核定成本；方案采用匹配产品或金蝶代码对应的参考价，无参考价时待核价。临时产品新增不导入手填 A1。</p>
    </div>
    <div v-if="dragging" class="solution-excel-drag-overlay" aria-live="polite">
      <Upload :size="24" aria-hidden="true" />
      <strong>松开以上传 Excel</strong>
      <small>{{ overlayHint }}</small>
    </div>
  </div>
</template>

<style scoped>
.solution-excel-import-panel {
  position: static;
}

.solution-excel-import-item {
  width: 100%;
  display: block;
  margin-bottom: 18px;
}

.solution-excel-import-mode {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 14px;
  padding: 10px 12px;
  border: 1px solid #dbeafe;
  border-radius: 9px;
  background: #f8fbff;
}

.solution-excel-import-mode-label {
  color: #334155;
  font-size: 13px;
  font-weight: 800;
}

.solution-excel-import-mode-note {
  flex: 1 1 180px;
  min-width: 160px;
  color: #64748b;
  font-size: 11px;
  line-height: 1.45;
}

.solution-excel-import-label {
  display: flex;
  width: 100%;
  min-height: 32px;
  min-width: 0;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 7px;
  color: #334155;
  font-size: 14px;
}

.solution-excel-field-name {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.solution-excel-field-name i {
  color: #f56c6c;
  font-style: normal;
}

.solution-excel-template-button {
  min-height: 28px;
  margin-left: auto;
  padding: 0 10px;
  border-radius: 7px;
  font-size: 11px;
  font-weight: 750;
}

.solution-excel-import-drop {
  box-sizing: border-box;
  width: 100%;
  min-height: 104px;
  padding: 15px 16px;
  border: 1.5px dashed #93c5fd;
  border-radius: 11px;
  background: #f7fbff;
  box-shadow: inset 0 0 0 1px rgba(219, 234, 254, .55);
}

.solution-excel-import-drop:hover,
.solution-excel-import-drop:focus-visible,
.solution-excel-import-drop.is-dragging {
  border-color: #2563eb;
  background: #eff6ff;
  box-shadow: inset 0 0 0 1px rgba(147, 197, 253, .6), 0 5px 16px rgba(37, 99, 235, .08);
}

.solution-excel-import-icon {
  display: inline-flex;
  width: 46px;
  height: 36px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  border: 1px solid #bbf7d0;
  border-radius: 9px;
  background: #dcfce7;
  color: #15803d;
  font-size: 11px;
  font-weight: 800;
}

.solution-excel-import-copy {
  display: flex;
  min-width: 0;
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
}

.solution-excel-import-copy strong {
  max-width: 100%;
  overflow: hidden;
  color: #1e3a8a;
  font-size: 13px;
  font-weight: 800;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.solution-excel-import-copy small {
  color: #64748b;
  font-size: 11px;
}

.solution-excel-file-meta {
  box-sizing: border-box;
  display: flex;
  width: 100%;
  min-height: 32px;
  margin-top: 7px;
  padding: 0 10px;
  align-items: center;
  justify-content: space-between;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
  background: #f8fafc;
  color: #64748b;
  font-size: 12px;
}

.solution-excel-import-hint {
  margin: 8px 0 0;
  color: #718096;
  font-size: 11px;
  line-height: 1.5;
}

.solution-excel-drag-overlay {
  position: absolute;
  z-index: 20;
  inset: -6px 0;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  gap: 7px;
  border: 2px dashed #2563eb;
  border-radius: 12px;
  background: rgba(239, 246, 255, .96);
  color: #1d4ed8;
  pointer-events: none;
}

.solution-excel-drag-overlay strong {
  font-size: 15px;
  font-weight: 800;
}

.solution-excel-drag-overlay small {
  color: #64748b;
  font-size: 11px;
}
</style>
