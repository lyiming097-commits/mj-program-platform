<template>
  <div v-loading="loading" class="audit-wrap">
    <el-table :data="logs" stripe size="small" empty-text="暂无操作记录" class="audit-table">
      <el-table-column label="时间" width="158">
        <template #default="{row}">{{ formatDate(row.created_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="170">
        <template #default="{row}">
          <el-tag :type="actionTag(row.action)" size="small">{{ objectLabel(row.object_type) }}·{{ actionLabel(row.action) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="operator_name" label="操作人" width="120" show-overflow-tooltip />
      <el-table-column label="变更内容" min-width="300">
        <template #default="{row}">
          <span class="summary-text">{{ row.change_summary || fallbackSummary(row) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="" width="50" align="center">
        <template #default="{row}">
          <el-button v-if="hasDetail(row)" size="small" link type="primary" @click="showDetail(row)">详情</el-button>
        </template>
      </el-table-column>
    </el-table>

    <div class="pagination-wrap" v-if="total > pageSize">
      <el-pagination
        v-model:current-page="page" :page-size="pageSize" :total="total"
        layout="total, prev, pager, next" size="small" @current-change="loadLogs"
      />
    </div>

    <el-dialog v-model="detailVisible" title="变更详情" width="500px" class="detail-dialog" append-to-body>
      <div v-if="changedFields.length" class="changed-list">
        <div v-for="f in changedFields" :key="f.key" class="changed-row">
          <span class="changed-label">{{ f.label }}</span>
          <div class="changed-values">
            <span class="changed-old">{{ f.oldVal }}</span>
            <el-icon :size="14" class="changed-arrow"><ArrowRight /></el-icon>
            <span class="changed-new">{{ f.newVal }}</span>
          </div>
        </div>
      </div>
      <div v-else class="muted">无字段变更明细</div>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import api from '../api'

const props = defineProps({
  objectType: { type: String, default: '' },
  objectId: { type: Number, default: null },
  opportunityId: { type: Number, default: null },
})

const loading = ref(false)
const logs = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const detailVisible = ref(false)
const detailRow = ref(null)
let loadRequestId = 0

const fieldLabelMap = {
  name: '名称', customer_name: '客户', stage: '阶段',
  order_type: '订单类型', expected_amount: '总额', our_amount: '我方金额',
  success_rate: '成功率', expected_close_date: '成交日',
  project_start_date: '开始日期', project_end_date: '结束日期',
  classroom_count: '教室数', key_contact: '联系人',
  requirement_description: '采购需求', project_overview: '商机概况',
  our_products: '可参与产品', competitor_info: '竞品情况', dealer_info: '经销商情况',
  is_favorite: '收藏', is_pinned: '置顶',
  total_amount: '总价', discount: '折扣', status: '状态',
  total_cost: '总成本', sales_margin_rate: '业务员毛利率',
  dealer_margin_rate: '经销商毛利率', budget_discount_rate: '预算折扣率',
  remark: '备注', change_description: '变更说明', is_current: '当前方案',
  classroom_configs: '教室配置',
  classroom: '教室', count: '数量', items_deleted: '删除商品数',
  product_name: '商品', classroom_type: '教室', quantity: '数量',
  unit_price: '单价', cost_price: '成本价', subtotal: '小计',
  sort_order: '排序', specs: '规格参数', items: '商品明细',
}
const hiddenKeys = new Set([
  'id', 'item_id', 'solution_id', 'product_id', 'opportunity_id', 'operator_id',
  'created_at', 'updated_at', 'created_by', 'item_count', 'items', 'snapshot_json',
  'source_opportunity_id', 'opportunity_presales_completed', 'opportunity_name', 'customer_name',
])

function getChanges(log) {
  const before = log.before_json || {}
  const after = log.after_json || {}
  const allKeys = [...new Set([...Object.keys(before), ...Object.keys(after)])]
  return allKeys
    .filter(k => !hiddenKeys.has(k))
    .filter(k => normalizeVal(before[k]) !== normalizeVal(after[k]))
    .map(k => ({
      key: k, label: fieldLabelMap[k] || k,
      oldVal: formatVal(before[k], k), newVal: formatVal(after[k], k),
    }))
}

function hasDetail(log) {
  return getChanges(log).length > 0
}

const changedFields = computed(() => detailRow.value ? getChanges(detailRow.value) : [])

function formatVal(v, key = '') {
  if (v === null || v === undefined || v === '') return '空'
  if (typeof v === 'boolean') return v ? '是' : '否'
  if (typeof v === 'number') return v.toLocaleString('zh-CN')
  if (Array.isArray(v)) {
    if (v.length === 0) return '空'
    const names = v.map(item => item?.product_name || item?.name).filter(Boolean)
    if (names.length) {
      const visible = names.slice(0, 3).join('、')
      return names.length > 3 ? `${visible} 等 ${names.length} 项` : visible
    }
    return `${v.length} 项`
  }
  if (typeof v === 'object') {
    if (key === 'classroom_configs') {
      const entries = Object.entries(v)
      if (!entries.length) return '空'
      return entries.map(([name, config]) => {
        const count = typeof config === 'object' && config !== null ? config.count : config
        return `${name} ${Number(count) || 1} 间`
      }).join('、')
    }
    if ('classroom' in v && 'count' in v) return `${v.classroom} / ${v.count}`
    if ('product_name' in v) return v.product_name
    return '已设置'
  }
  return String(v)
}
function normalizeVal(v) {
  if (v === undefined || v === null || v === '') return ''
  if (typeof v === 'object') return JSON.stringify(v)
  return String(v)
}
function fallbackSummary(log) {
  const changes = getChanges(log)
  if (changes.length) return `涉及 ${changes.map(f => f.label).join('、')}`
  return '--'
}
function objectLabel(t) { const m = { opportunity: '商机', solution: '方案' }; return m[t] || t }
function actionLabel(a) {
  const m = {
    create: '新建', update: '更新', delete: '删除', stage_change: '阶段变更', copy: '复制',
    create_version: '生成新版本', submit_version: '提交版本审核',
    approve_version: '审核通过', reject_version: '审核驳回',
    create_classroom: '新建教室', delete_classroom: '删除教室', update_classroom: '修改教室',
    create_item: '添加商品', update_item: '修改商品', delete_item: '删除商品',
  }
  return m[a] || a
}
function actionTag(a) {
  const m = {
    create: 'success', update: 'primary', delete: 'danger', stage_change: 'warning', copy: 'info',
    create_version: 'primary', submit_version: 'warning', approve_version: 'success', reject_version: 'danger',
    create_classroom: 'success', delete_classroom: 'danger', update_classroom: 'warning',
    create_item: 'success', update_item: 'primary', delete_item: 'danger',
  }
  return m[a] || 'info'
}
function formatDate(d) {
  if (!d) return '--'
  const text = d?.substring?.(0, 16) || d
  return String(text).replace('T', ' ')
}
function showDetail(log) { detailRow.value = log; detailVisible.value = true }
async function loadLogs() {
  const requestId = ++loadRequestId
  loading.value = true
  try {
    const params = { page: page.value, page_size: pageSize.value }
    if (props.opportunityId) { params.opportunity_id = props.opportunityId }
    else {
      if (props.objectType) params.object_type = props.objectType
      if (props.objectId !== null) params.object_id = props.objectId
    }
    const res = await api.get('/audit-logs', { params })
    if (requestId !== loadRequestId) return
    logs.value = res.data.items || []
    total.value = res.data.total || 0
  } finally {
    if (requestId === loadRequestId) loading.value = false
  }
}
watch(
  () => [props.objectType, props.objectId, props.opportunityId],
  () => {
    page.value = 1
    detailVisible.value = false
    detailRow.value = null
    loadLogs()
  },
  { immediate: true },
)
</script>

<style scoped>
.audit-wrap { background: #fff; border-radius: 8px; }
.audit-table :deep(.el-table__header th) { background: #f8fafc; color: #64748b; font-weight: 600; }
.audit-table :deep(.el-tag) { max-width: 100%; white-space: nowrap; }
.audit-table :deep(.cell) { line-height: 1.45; }
.pagination-wrap { margin-top: 12px; display: flex; justify-content: center; }
.summary-text { display: block; color: #64748b; font-size: 13px; line-height: 1.6; white-space: normal; overflow-wrap: anywhere; }

.changed-list { display: flex; flex-direction: column; gap: 8px; }
.changed-row {
  display: flex; align-items: center; justify-content: space-between;
  padding: 10px 16px; background: #f8fafc; border-radius: 8px;
  border: 1px solid #e2e8f0; gap: 16px;
}
.changed-label { font-size: 14px; color: #334155; font-weight: 500; }
.changed-values { display: flex; align-items: center; gap: 10px; font-size: 14px; }
.changed-old { color: #94a3b8; text-decoration: line-through; }
.changed-new { color: #2563eb; font-weight: 700; }
.changed-arrow { color: #cbd5e1; }
.muted { color: #94a3b8; text-align: center; padding: 32px 20px; }
</style>

