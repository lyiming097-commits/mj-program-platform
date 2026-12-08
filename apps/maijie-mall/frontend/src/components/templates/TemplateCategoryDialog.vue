<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { FolderPlus, Save } from '@lucide/vue'
import api from '../../api'
import { confirmDiscardChanges } from '../../utils/unsavedChanges'

const visible = defineModel({ type: Boolean, default: false })
const props = defineProps({ scope: { type: String, required: true }, category: { type: Object, default: null } })
const emit = defineEmits(['saved', 'dirty-change', 'busy-change'])
const form = reactive({ name: '' })
const initialName = ref('')
const nameInput = ref(null)
const saving = ref(false)
const errorMessage = ref('')
const dirty = computed(() => visible.value && form.name !== initialName.value)
watch([visible, () => props.category?.id], ([open]) => {
  if (!open) return
  form.name = props.category?.name || ''
  initialName.value = form.name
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
  const name = form.name.trim()
  if (!name) { errorMessage.value = '请输入分类名称'; return }
  if (saving.value) return
  saving.value = true
  errorMessage.value = ''
  try {
    const response = props.category?.id
      ? await api.put(`/solution-template-categories/${props.category.id}`, { name })
      : await api.post('/solution-template-categories', { name, scope: props.scope })
    initialName.value = form.name
    visible.value = false
    ElMessage.success(props.category?.id ? '分类已保存' : '分类已创建')
    emit('saved', response.data)
  } catch (error) { errorMessage.value = error?.response?.data?.message || error?.message || '保存失败，请重试' }
  finally { saving.value = false }
}
</script>

<template>
  <el-dialog v-model="visible" :title="category?.id ? '重命名分类' : '新建模板分类'" width="min(460px, 92vw)" append-to-body class="modern-dialog" :before-close="beforeClose" @opened="nameInput?.focus()">
    <el-form label-position="top" :disabled="saving" @submit.prevent="save"><el-form-item label="分类名称" required><el-input ref="nameInput" v-model="form.name" maxlength="100" show-word-limit placeholder="例如：教学空间、实验实训、会议空间" @keyup.enter="save" /></el-form-item></el-form>
    <p v-if="errorMessage" class="category-error" role="alert">{{ errorMessage }}</p>
    <template #footer><el-button :disabled="saving" @click="cancel">取消</el-button><el-button type="primary" :loading="saving" @click="save"><component :is="category?.id ? Save : FolderPlus" :size="15" />{{ saving ? '保存中...' : category?.id ? '保存' : '创建分类' }}</el-button></template>
  </el-dialog>
</template>

<style scoped>
.category-error { margin: 10px 0 0; color: #dc2626; font-size: 13px; }
:deep(.el-button > span) { gap: 6px; }
</style>
