<template>
  <div class="audit-logs-page">
    <el-card shadow="never">
      <template #header><span>审计日志</span></template>
      <el-table :data="logs" v-loading="loading" stripe max-height="600" class="audit-table">
        <el-table-column label="时间" width="240">
          <template #header>
            <span>时间</span>
            <el-date-picker v-model="dateRange" class="column-filter date-filter" type="daterange" range-separator="至" start-placeholder="开始" end-placeholder="结束" @change="search" />
          </template>
          <template #default="{row}">{{ formatDate(row.created_at) }}</template>
        </el-table-column>
        <el-table-column prop="object_type" label="对象类型" width="140">
          <template #header>
            <span>对象类型</span>
            <el-select v-model="filters.object_type" class="column-filter" placeholder="全部" clearable @change="search">
              <el-option label="商品" value="product" />
              <el-option label="商机" value="opportunity" />
              <el-option label="方案" value="solution" />
              <el-option label="方案项" value="solution_item" />
            </el-select>
          </template>
        </el-table-column>
        <el-table-column prop="object_id" label="对象ID" width="80" />
        <el-table-column label="操作" width="140">
          <template #header>
            <span>操作</span>
            <el-select v-model="filters.action" class="column-filter" placeholder="全部" clearable @change="search">
              <el-option label="创建" value="create" />
              <el-option label="更新" value="update" />
              <el-option label="删除" value="delete" />
              <el-option label="阶段变更" value="stage_change" />
              <el-option label="价格变更" value="price_change" />
            </el-select>
          </template>
          <template #default="{row}">
            <el-tag size="small">{{ actionLabel(row.action) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="operator_name" label="操作人" width="100" />
        <el-table-column prop="change_summary" label="变更说明" min-width="250" show-overflow-tooltip />
        <el-table-column prop="ip_address" label="IP" width="130" />
        <el-table-column label="详情" width="70">
          <template #default="{row}">
            <el-button size="small" link @click="showDetail(row)">查看</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination-wrapper" v-if="total > 0">
        <el-pagination
          v-model:current-page="page"
          :page-size="pageSize"
          :total="total"
          layout="total, prev, pager, next"
          size="small"
          @current-change="loadLogs"
        />
      </div>
    </el-card>

    <el-dialog v-model="detailVisible" title="操作详情" width="600px" append-to-body>
      <el-descriptions :column="2" border>
        <el-descriptions-item label="操作对象">{{ detailRow?.object_type }}</el-descriptions-item>
        <el-descriptions-item label="对象ID">{{ detailRow?.object_id }}</el-descriptions-item>
        <el-descriptions-item label="操作类型">{{ actionLabel(detailRow?.action) }}</el-descriptions-item>
        <el-descriptions-item label="操作人">{{ detailRow?.operator_name }}</el-descriptions-item>
        <el-descriptions-item label="操作时间" :span="2">{{ formatDate(detailRow?.created_at) }}</el-descriptions-item>
        <el-descriptions-item label="变更说明" :span="2">{{ detailRow?.change_summary || '--' }}</el-descriptions-item>
      </el-descriptions>
      <el-divider>变更数据</el-divider>
      <el-row :gutter="16">
        <el-col :span="12">
          <h4>变更前</h4>
          <pre>{{ JSON.stringify(detailRow?.before_json, null, 2) || '--' }}</pre>
        </el-col>
        <el-col :span="12">
          <h4>变更后</h4>
          <pre>{{ JSON.stringify(detailRow?.after_json, null, 2) || '--' }}</pre>
        </el-col>
      </el-row>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import api from '../api'

const loading = ref(false)
const logs = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const detailVisible = ref(false)
const detailRow = ref(null)
const dateRange = ref(null)

const filters = reactive({
  object_type: '',
  action: '',
  start_date: '',
  end_date: '',
})

function actionLabel(a) {
  const map = {
    create: '创建', update: '更新', delete: '删除',
    status_change: '状态变更', stage_change: '阶段变更',
    price_change: '价格变更', copy: '复制',
  }
  return map[a] || a
}

function formatDate(d) {
  if (!d) return '--'
  return d?.substring?.(0, 19) || d
}

function showDetail(row) {
  detailRow.value = row
  detailVisible.value = true
}

async function loadLogs() {
  loading.value = true
  try {
    const params = { page: page.value, page_size: pageSize.value }
    if (filters.object_type) params.object_type = filters.object_type
    if (filters.action) params.action = filters.action
    if (filters.start_date) params.start_date = filters.start_date
    if (filters.end_date) params.end_date = filters.end_date
    const res = await api.get('/audit-logs', { params })
    logs.value = (res.data.items || []).sort((a, b) => (b.created_at || '').localeCompare(a.created_at || ''))
    total.value = res.data.total || 0
  } finally { loading.value = false }
}

function search() {
  if (dateRange.value && dateRange.value.length === 2) {
    filters.start_date = dateRange.value[0].toISOString().substring(0, 10)
    filters.end_date = dateRange.value[1].toISOString().substring(0, 10)
  } else {
    filters.start_date = ''
    filters.end_date = ''
  }
  page.value = 1
  loadLogs()
}

onMounted(() => loadLogs())
</script>

<style scoped>
.audit-logs-page { max-width: 1400px; }
.audit-table :deep(.el-table__header th.el-table__cell) { height: 72px; vertical-align: top; }
.audit-table :deep(.el-table__header th.el-table__cell > .cell) { position: relative; min-height: 56px; padding-top: 2px; }
.column-filter { position: absolute; right: 0; bottom: 0; left: 0; width: 100%; }
.column-filter :deep(.el-input__wrapper),
.column-filter :deep(.el-select__wrapper) { min-height: 27px; border-radius: 5px; background: #fff; box-shadow: 0 0 0 1px #d8e0e9 inset; }
.column-filter :deep(.el-input__inner),
.column-filter :deep(.el-select__selected-item) { font-size: 11px; font-weight: 500; }
.date-filter :deep(.el-range-input),
.date-filter :deep(.el-range-separator) { font-size: 10px; }
.pagination-wrapper { margin-top: 12px; display: flex; justify-content: center; }
pre { margin: 0; font-size: 12px; max-height: 300px; overflow-y: auto; }
</style>
