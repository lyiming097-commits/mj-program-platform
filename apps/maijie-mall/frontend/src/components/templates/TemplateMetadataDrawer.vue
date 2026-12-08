<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Save } from '@lucide/vue'
import api from '../../api'
import { confirmDiscardChanges, stableSnapshot } from '../../utils/unsavedChanges'

const visible = defineModel({ type: Boolean, default: false })
const props = defineProps({ template: { type: Object, default: null }, categories: { type: Array, default: () => [] } })
const emit = defineEmits(['saved', 'dirty-change', 'busy-change'])
const form = reactive({ category_id: null, usage_scenarios: '', main_equipment: '' })
const initial = ref('')
const saving = ref(false)
const errorMessage = ref('')
const dirty = computed(() => visible.value && stableSnapshot(form) !== initial.value)

watch([visible, () => props.template?.id], ([open]) => {
  if (!open) return
  Object.assign(form, { category_id: props.template?.category_id || null, usage_scenarios: props.template?.usage_scenarios || '', main_equipment: props.template?.main_equipment || '' })
  initial.value = stableSnapshot(form)
  errorMessage.value = ''
})
watch(dirty, value => emit('dirty-change', value), { immediate: true })
watch(saving, value => emit('busy-change', value), { immediate: true })

async function beforeClose(done) {
  if (saving.value) return
  if (dirty.value && !(await confirmDiscardChanges({ title: '是否放弃修改' }))) return
  done()
}
function cancel() { beforeClose(() => { visible.value = false }) }

async function save() {
  if (saving.value || !props.template?.id) return
  if (!form.category_id) { errorMessage.value = '请选择模板分类'; return }
  saving.value = true
  errorMessage.value = ''
  try {
    const response = await api.put(`/solution-templates/${props.template.id}/preview`, { ...form })
    initial.value = stableSnapshot(form)
    visible.value = false
    ElMessage.success('模板简介已保存')
    emit('saved', response.data)
  } catch (error) {
    errorMessage.value = error?.response?.data?.message || error?.message || '保存失败，请重试'
  } finally { saving.value = false }
}
</script>

<template>
  <el-drawer v-model="visible" title="编辑模板简介" size="min(640px, 94vw)" append-to-body class="template-metadata-drawer" :before-close="beforeClose">
    <div class="metadata-title"><span>教室类型名称</span><strong>{{ template?.name }}</strong></div>
    <el-form label-position="top" :disabled="saving" class="metadata-form" @submit.prevent>
      <el-form-item label="所属分类" required><el-select v-model="form.category_id" placeholder="选择模板分类" style="width: 100%"><el-option v-for="category in categories" :key="category.id" :label="category.name" :value="category.id" /></el-select></el-form-item>
      <el-form-item label="适用场景"><el-input v-model="form.usage_scenarios" type="textarea" :autosize="{ minRows: 5, maxRows: 10 }" maxlength="4000" show-word-limit placeholder="每行填写一个适用场景，例如：&#10;常规教室，面积80平方米左右&#10;线上、线下学生同上一节课&#10;双师课堂，多个班级同时上课" /></el-form-item>
      <el-form-item label="主要设备"><el-input v-model="form.main_equipment" type="textarea" :autosize="{ minRows: 6, maxRows: 12 }" maxlength="4000" show-word-limit placeholder="每行填写一项设备，例如：&#10;智慧教学一体机&#10;回显大屏&#10;学生跟踪摄像机&#10;无线领夹麦" /></el-form-item>
      <p class="metadata-note">填写内容会展示在模板行的悬浮预览中。</p>
      <p v-if="errorMessage" class="metadata-error" role="alert">{{ errorMessage }}</p>
    </el-form>
    <template #footer><el-button :disabled="saving" @click="cancel">取消</el-button><el-button type="primary" :loading="saving" @click="save"><Save :size="15" />{{ saving ? '保存中...' : '保存简介' }}</el-button></template>
  </el-drawer>
</template>

<style scoped>
.metadata-title { display: grid; gap: 7px; padding: 15px 17px; margin-bottom: 24px; border: 1px solid #e2e8f0; border-radius: 8px; background: #f8fafc; }
.metadata-title span { color: #64748b; font-size: 12px; }
.metadata-title strong { color: #0f172a; font-size: 18px; font-weight: 700; overflow-wrap: anywhere; }
.metadata-form :deep(.el-form-item) { margin-bottom: 22px; }
.metadata-form :deep(.el-form-item__label) { color: #334155; font-size: 13px; font-weight: 650; }
.metadata-form :deep(.el-textarea__inner) { padding: 10px 12px 24px; line-height: 1.8; border-radius: 8px; }
.metadata-note { margin: 0; color: #94a3b8; font-size: 12px; line-height: 1.7; }
.metadata-error { color: #dc2626; font-size: 13px; }
:deep(.el-button > span) { gap: 6px; }
</style>
