<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { CheckCircle2, FileSpreadsheet, XCircle } from 'lucide-vue-next'
import api, { apiFetchRaw } from '../api'
import { confirmDiscardChanges } from '../utils/unsavedChanges'
import SolutionExcelImportPanel from './solution/SolutionExcelImportPanel.vue'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
})

const emit = defineEmits(['update:modelValue', 'completed'])
const file = ref(null)
const importing = ref(false)
const result = ref(null)

const canSubmit = computed(() => Boolean(file.value) && !importing.value && !result.value)

function hasUnsavedFile() {
  return Boolean(file.value && !result.value)
}

async function close() {
  if (importing.value) return
  if (hasUnsavedFile() && !(await confirmDiscardChanges({
    message: '当前选择的 Excel 文件尚未导入，退出后将不会保留。',
  }))) return
  emit('update:modelValue', false)
}

async function beforeClose(done) {
  if (importing.value) return
  if (hasUnsavedFile() && !(await confirmDiscardChanges({
    message: '当前选择的 Excel 文件尚未导入，退出后将不会保留。',
  }))) return
  done()
}

function reset() {
  file.value = null
  result.value = null
}

watch(() => props.modelValue, (visible) => {
  if (visible) reset()
})

function templateFilename(response, fallback) {
  const disposition = response.headers.get('Content-Disposition') || ''
  const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1]
  if (encoded) {
    try { return decodeURIComponent(encoded) } catch { /* fallback */ }
  }
  return disposition.match(/filename="?([^";]+)"?/i)?.[1] || fallback
}

async function downloadTemplate() {
  try {
    const response = await apiFetchRaw(
      '/api/maijie-mall/temp-products/import-template',
      { method: 'GET' },
      null,
      { timeoutMs: 60000 },
    )
    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = templateFilename(response, '迈杰商城-临时商品批量新增模板.xlsx')
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
    ElMessage.success('Excel 模板已下载')
  } catch (error) {
    ElMessage.error(error?.message || '模板下载失败')
  }
}

async function submit() {
  if (!file.value) {
    ElMessage.warning('请选择要导入的 Excel 文件')
    return
  }
  importing.value = true
  try {
    const formData = new FormData()
    formData.append('file', file.value)
    const response = await api.post('/temp-products/batch-import', formData)
    result.value = response.data || null
    if (response.data?.created_count) emit('completed', response.data)
    ElMessage.success(response.message || '批量新增完成')
  } catch (error) {
    if (!error?.response) ElMessage.error(error?.message || '批量新增失败')
  } finally {
    importing.value = false
  }
}
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    title="批量新增临时商品"
    width="620px"
    class="temp-product-batch-dialog"
    :close-on-click-modal="false"
    :before-close="beforeClose"
  >
    <div class="batch-intro">
      <div class="batch-intro-icon"><FileSpreadsheet :size="20" /></div>
      <div>
        <strong>按模板一次新增多个临时商品</strong>
        <p>每一行对应一个商品。设备名称会写入产品简称，报价单价写入指导价；具有 A1 核价权限时才导入成本价。</p>
      </div>
    </div>

    <SolutionExcelImportPanel
      v-model="file"
      business-type="product"
      overlay-hint="松开以上传临时商品 Excel"
      file-description="临时商品：每行新增一个商品"
      format-hint="设备名称为必填项；其余字段可留空。每行会直接创建临时商品，不与产品档案匹配。"
      @download-template="downloadTemplate"
    />

    <div v-if="result" class="batch-result" aria-live="polite">
      <div class="batch-result-summary">
        <span class="success"><CheckCircle2 :size="15" />已新增 {{ result.created_count || 0 }} 个</span>
        <span v-if="result.failed_count" class="failed"><XCircle :size="15" />{{ result.failed_count }} 行未导入</span>
        <span v-if="result.a1_ignored_count">{{ result.a1_ignored_count }} 行手填 A1 未导入，等待核价</span>
      </div>
      <div v-if="result.failed?.length" class="batch-failures">
        <div v-for="failure in result.failed" :key="`${failure.row}-${failure.name || ''}`">
          第 {{ failure.row }} 行{{ failure.name ? `「${failure.name}」` : '' }}：{{ failure.reason }}
        </div>
      </div>
    </div>

    <template #footer>
      <el-button @click="close">关闭</el-button>
      <el-button type="primary" :loading="importing" :disabled="!canSubmit" @click="submit">
        {{ importing ? '正在新增...' : '开始批量新增' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.batch-intro { display: flex; align-items: flex-start; gap: 11px; margin-bottom: 16px; padding: 12px 13px; border: 1px solid #dbeafe; border-radius: 9px; background: #f8fbff; }
.batch-intro-icon { display: grid; width: 34px; height: 34px; flex: 0 0 auto; place-items: center; border-radius: 8px; background: #dbeafe; color: #2563eb; }
.batch-intro strong { display: block; color: #1e3a8a; font-size: 14px; }
.batch-intro p { margin: 4px 0 0; color: #64748b; font-size: 12px; line-height: 1.55; }
.batch-result { margin-top: 14px; border-top: 1px solid #e2e8f0; padding-top: 12px; }
.batch-result-summary { display: flex; align-items: center; gap: 16px; color: #475569; font-size: 12px; font-weight: 700; }
.batch-result-summary span { display: inline-flex; align-items: center; gap: 4px; }
.batch-result-summary .success { color: #047857; }
.batch-result-summary .failed { color: #b45309; }
.batch-failures { max-height: 120px; overflow: auto; margin-top: 8px; border: 1px solid #fee2e2; border-radius: 6px; background: #fff7f7; padding: 8px 10px; color: #b91c1c; font-size: 11px; line-height: 1.7; }
</style>
