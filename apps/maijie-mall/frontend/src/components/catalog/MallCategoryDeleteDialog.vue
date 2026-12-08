<script setup>
import { ref, watch } from 'vue'
import { confirmDiscardChanges } from '../../utils/unsavedChanges'

const visible = defineModel({ type: Boolean, default: false })
const targetId = defineModel('targetId', { type: Number, default: null })
const props = defineProps({
  row: { type: Object, default: null },
  impact: { type: Object, required: true },
  targetOptions: { type: Array, default: () => [] },
  loading: Boolean,
  deleting: Boolean,
})
const emit = defineEmits(['confirm'])
const initialTargetId = ref(null)

watch(visible, isOpen => {
  if (isOpen) initialTargetId.value = targetId.value
})

function hasUnsavedSelection() {
  return props.impact.requires_migration
    && Number(targetId.value || 0) !== Number(initialTargetId.value || 0)
}

async function requestClose() {
  if (props.deleting) return
  if (hasUnsavedSelection() && !(await confirmDiscardChanges({
    message: '当前选择的承接类目尚未提交，退出后将不会保留。',
  }))) return
  visible.value = false
}

async function beforeClose(done) {
  if (props.deleting) return
  if (hasUnsavedSelection() && !(await confirmDiscardChanges({
    message: '当前选择的承接类目尚未提交，退出后将不会保留。',
  }))) return
  done()
}

function scopeLabel(value) {
  return { own: '迈杰自有', partner: '合作品牌', temp: '临时产品' }[value] || '未设置'
}
</script>

<template>
  <el-dialog v-model="visible" title="删除商城类目" width="560px" class="catalog-dialog" :close-on-click-modal="!deleting" :before-close="beforeClose">
    <div v-loading="loading" class="delete-content">
      <div class="delete-category">
        <span class="delete-icon"><el-icon><FolderDelete /></el-icon></span>
        <div><small>当前类目</small><strong>{{ row?.name || '--' }}</strong></div>
        <span class="scope-label">{{ scopeLabel(row?.product_scope) }}</span>
      </div>
      <el-alert
        :type="impact.requires_migration ? 'warning' : 'info'"
        :closable="false"
        show-icon
        :title="impact.requires_migration ? '该类目仍有关联数据，删除前必须迁移' : '该类目没有关联数据，可以直接删除'"
      />
      <div class="impact-grid">
        <div><span>正式商品</span><strong>{{ impact.product_count || 0 }}</strong></div>
        <div><span>临时产品</span><strong>{{ impact.temp_product_count || 0 }}</strong></div>
      </div>
      <el-form v-if="impact.requires_migration" label-position="top">
        <el-form-item label="承接类目">
          <el-select v-model="targetId" class="full-width" filterable placeholder="请选择同商品范围的二级类目" :disabled="!targetOptions.length">
            <el-option v-for="item in targetOptions" :key="item.id" :label="`${item.parentName} / ${item.name}`" :value="item.id" />
          </el-select>
        </el-form-item>
        <p v-if="!targetOptions.length" class="delete-warning">没有可承接的启用类目，请先新建同范围的二级类目。</p>
      </el-form>
    </div>
    <template #footer>
      <el-button @click="requestClose">取消</el-button>
      <el-button type="danger" :loading="deleting" :disabled="loading || (impact.requires_migration && !targetId)" @click="emit('confirm')">
        <el-icon><Delete /></el-icon>确认删除
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.delete-content { display: grid; gap: 14px; }
.delete-category { display: flex; align-items: center; gap: 11px; border: 1px solid #e2e8f0; border-radius: 7px; background: #f8fafc; padding: 12px; }
.delete-icon { display: inline-flex; width: 34px; height: 34px; align-items: center; justify-content: center; border-radius: 6px; background: #fee2e2; color: #dc2626; }
.delete-category div { min-width: 0; flex: 1; }
.delete-category small, .delete-category strong { display: block; }
.delete-category small { color: #94a3b8; font-size: 11px; }
.delete-category strong { margin-top: 3px; overflow: hidden; color: #1e293b; font-size: 15px; text-overflow: ellipsis; white-space: nowrap; }
.scope-label { border: 1px solid #cbd5e1; border-radius: 4px; padding: 3px 7px; color: #64748b; font-size: 11px; }
.impact-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.impact-grid div { border-bottom: 2px solid #dbeafe; background: #f8fafc; padding: 12px 14px; }
.impact-grid span, .impact-grid strong { display: block; }
.impact-grid span { color: #64748b; font-size: 12px; }
.impact-grid strong { margin-top: 5px; color: #1e40af; font-size: 22px; font-variant-numeric: tabular-nums; }
.full-width { width: 100%; }
.delete-warning { margin: -8px 0 0; color: #b45309; font-size: 12px; }
@media (max-width: 560px) { .impact-grid { grid-template-columns: 1fr; } }
</style>
