<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { confirmDiscardChanges, stableSnapshot } from '../../utils/unsavedChanges'

const visible = defineModel({ type: Boolean, default: false })
const props = defineProps({
  editing: { type: Object, default: null },
  level: { type: String, default: 'first' },
  initialParentId: { type: Number, default: null },
  firstLevelOptions: { type: Array, default: () => [] },
  saving: Boolean,
})
const emit = defineEmits(['save'])
const formRef = ref(null)
const form = reactive({
  name: '',
  parent_id: null,
  product_scope: 'own',
  sort_order: 0,
  status: 'active',
  description: '',
})
const initialSnapshot = ref('')

function formSnapshot() {
  return stableSnapshot(form)
}

const dialogTitle = computed(() => {
  if (props.editing) return '编辑商城类目'
  return props.level === 'first' ? '新建一级类目' : '新增二级类目'
})
const selectedParent = computed(() => props.firstLevelOptions.find(item => Number(item.id) === Number(form.parent_id)))
const rules = {
  name: [{ required: true, message: '请输入类目名称', trigger: 'blur' }],
  parent_id: [{
    validator: (_rule, value, callback) => {
      if (props.level === 'second' && !value) callback(new Error('请选择一级类目'))
      else callback()
    },
    trigger: 'change',
  }],
}

function resetForm() {
  const row = props.editing
  form.name = row?.name || ''
  form.parent_id = props.level === 'second' ? (row?.parent_id || props.initialParentId) : null
  form.product_scope = row?.product_scope || 'own'
  form.sort_order = Number(row?.sort_order) || 0
  form.status = row?.status || 'active'
  form.description = row?.description || ''
  initialSnapshot.value = formSnapshot()
  nextTick(() => formRef.value?.clearValidate())
}

function hasUnsavedChanges() {
  return formSnapshot() !== initialSnapshot.value
}

async function requestClose() {
  if (props.saving) return
  if (hasUnsavedChanges() && !(await confirmDiscardChanges())) return
  visible.value = false
}

async function beforeClose(done) {
  if (props.saving) return
  if (hasUnsavedChanges() && !(await confirmDiscardChanges())) return
  done()
}

async function submit() {
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  emit('save', {
    name: form.name.trim(),
    parent_id: props.level === 'first' ? null : form.parent_id,
    product_scope: props.level === 'first' ? form.product_scope : undefined,
    sort_order: Number(form.sort_order) || 0,
    status: form.status,
    description: form.description.trim(),
  })
}

watch(() => visible.value, (isOpen) => { if (isOpen) resetForm() })
</script>

<template>
  <el-dialog v-model="visible" :title="dialogTitle" width="600px" class="catalog-dialog" :close-on-click-modal="!saving" :before-close="beforeClose">
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top">
      <el-form-item label="类目名称" prop="name">
        <el-input v-model="form.name" maxlength="100" show-word-limit placeholder="请输入类目名称" />
      </el-form-item>
      <el-row :gutter="14">
        <el-col :xs="24" :sm="12">
          <el-form-item v-if="level === 'second'" label="一级类目" prop="parent_id">
            <el-select v-model="form.parent_id" class="full-width" placeholder="请选择一级类目">
              <el-option v-for="item in firstLevelOptions" :key="item.id" :label="item.name" :value="item.id" />
            </el-select>
          </el-form-item>
          <el-form-item v-else label="商品范围">
            <el-select v-model="form.product_scope" class="full-width" :disabled="Boolean(editing)">
              <el-option label="迈杰自有" value="own" />
              <el-option label="合作品牌" value="partner" />
              <el-option label="临时产品" value="temp" />
            </el-select>
          </el-form-item>
        </el-col>
        <el-col :xs="24" :sm="12">
          <el-form-item label="状态">
            <el-select v-model="form.status" class="full-width">
              <el-option label="启用" value="active" />
              <el-option label="停用" value="inactive" />
            </el-select>
          </el-form-item>
        </el-col>
      </el-row>
      <div v-if="level === 'second'" class="scope-note">
        <el-icon><InfoFilled /></el-icon>
        商品范围将继承一级类目：{{ selectedParent?.name || '未选择' }}
      </div>
      <el-form-item label="排序">
        <el-input-number v-model="form.sort_order" :min="0" :max="9999" controls-position="right" class="full-width" />
      </el-form-item>
      <el-form-item label="描述">
        <el-input v-model="form.description" type="textarea" :rows="3" maxlength="500" show-word-limit placeholder="填写类目用途或商品范围说明" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="requestClose">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit"><el-icon><Check /></el-icon>保存</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.full-width { width: 100%; }
.scope-note { display: flex; align-items: center; gap: 7px; margin: -2px 0 16px; border-left: 3px solid #3b82f6; background: #eff6ff; padding: 10px 12px; color: #475569; font-size: 12px; }
</style>
