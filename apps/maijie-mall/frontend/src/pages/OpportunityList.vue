<template>
  <div class="opportunity-list">
    <el-card v-if="viewMode === 'kanban'" shadow="never" class="toolbar-card">
      <el-row justify="space-between" align="middle">
        <el-col :span="18">
          <el-space>
            <el-input
              v-model="filters.keyword"
              placeholder="搜索商机/客户..."
              clearable
              style="width: 220px"
              @input="scheduleSearch"
              @clear="search"
            >
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
            <el-select
              v-model="filters.stage"
              placeholder="阶段筛选"
              clearable
              style="width: 140px"
              @change="search"
            >
              <el-option v-for="s in stages" :key="s.key" :label="s.label" :value="s.key" />
            </el-select>
            <el-button type="primary" @click="search">搜索</el-button>
          </el-space>
        </el-col>
        <el-col :span="6" style="text-align: right">
          <el-button type="primary" @click="openCreateDialog">
            <el-icon><Plus /></el-icon>新建商机
          </el-button>
        </el-col>
      </el-row>
    </el-card>

    <div v-else class="list-actions">
      <el-button type="primary" @click="openCreateDialog"><el-icon><Plus /></el-icon>新建商机</el-button>
    </div>

    <div v-if="viewMode === 'kanban'" class="kanban-board">
      <div v-for="stage in stages" :key="stage.key" class="kanban-column">
        <div class="kanban-header">
          <span class="kanban-title">{{ stage.label }}</span>
          <el-tag size="small">{{ getCount(stage.key) }}</el-tag>
        </div>
        <div class="kanban-items">
          <div
            v-for="opp in getByStage(stage.key)"
            :key="opp.id"
            class="kanban-card"
            @click="$router.push(`/opportunity/${opp.id}`)"
          >
            <h5>{{ opp.name }}</h5>
            <p class="kanban-customer">{{ opp.customer_name }}</p>
            <div class="kanban-meta">
              <span>¥{{ formatPrice(opp.expected_amount) }}</span>
              <el-tag size="small">{{ opp.success_rate ?? '--' }}%</el-tag>
            </div>
          </div>
        </div>
      </div>
    </div>

    <el-card v-if="viewMode === 'table'" shadow="never" style="margin-top: 16px">
      <el-table :data="opportunities" v-loading="loading" stripe class="opportunity-table" @row-click="goDetail">
        <el-table-column prop="name" label="商机名称" min-width="240" show-overflow-tooltip>
          <template #header>
            <span>商机名称</span>
            <el-input v-model="filters.keyword" clearable class="column-filter" placeholder="搜索商机或客户" @input="scheduleSearch" @clear="search">
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
          </template>
        </el-table-column>
        <el-table-column prop="customer_name" label="终端客户" width="150" />
        <el-table-column label="阶段" width="120">
          <template #header>
            <span>阶段</span>
            <el-select v-model="filters.stage" clearable class="column-filter" placeholder="全部" @change="search">
              <el-option v-for="s in stages" :key="s.key" :label="s.label" :value="s.key" />
            </el-select>
          </template>
          <template #default="{ row }">
            <el-tag :type="stageTag(row.stage)">{{ stageLabel(row.stage) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="owner_name" label="负责人" width="100" />
        <el-table-column label="商机总金额" width="140">
          <template #default="{ row }">¥{{ formatPrice(row.expected_amount) }}</template>
        </el-table-column>
        <el-table-column label="成功率" width="80">
          <template #default="{ row }">{{ row.success_rate ?? '--' }}%</template>
        </el-table-column>
        <el-table-column label="预计成交" width="110">
          <template #default="{ row }">{{ row.expected_close_date || '--' }}</template>
        </el-table-column>
        <el-table-column prop="updated_at" label="更新时间" width="170">
          <template #default="{ row }">{{ formatDate(row.updated_at) }}</template>
        </el-table-column>
      </el-table>

      <div v-if="total > 0" class="pagination-wrapper">
        <el-pagination
          v-model:current-page="pagination.page"
          :page-size="pagination.page_size"
          :total="total"
          layout="total, prev, pager, next"
          @current-change="loadOpportunities"
        />
      </div>
    </el-card>

    <el-radio-group v-model="viewMode" size="small" style="margin-top: 12px">
      <el-radio-button value="table">表格视图</el-radio-button>
      <el-radio-button value="kanban">看板视图</el-radio-button>
    </el-radio-group>

    <el-dialog v-model="showCreateDialog" title="新建商机" width="600px" append-to-body :before-close="beforeCloseCreateDialog" @closed="resetCreateForm">
      <el-form ref="createFormRef" :model="createForm" :rules="createRules" label-width="120px">
        <el-form-item label="商机名称" prop="name">
          <el-input v-model="createForm.name" />
        </el-form-item>
        <el-form-item label="终端客户" prop="customer_name">
          <el-input v-model="createForm.customer_name" />
        </el-form-item>
        <el-form-item label="阶段">
          <el-select v-model="createForm.stage" style="width: 100%">
            <el-option v-for="s in stages" :key="s.key" :label="s.label" :value="s.key" />
          </el-select>
        </el-form-item>
        <el-form-item label="商机总金额">
          <el-input-number v-model="createForm.expected_amount" :min="0" :precision="2" style="width: 100%" />
        </el-form-item>
        <el-form-item label="成功率(%)">
          <el-input-number v-model="createForm.success_rate" :min="0" :max="100" style="width: 100%" />
        </el-form-item>
        <el-form-item label="预计成交日">
          <el-date-picker v-model="createForm.expected_close_date" type="date" style="width: 100%" />
        </el-form-item>
        <el-form-item label="需求描述">
          <el-input v-model="createForm.requirement_description" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="requestCloseCreateDialog">取消</el-button>
        <el-button type="primary" :loading="creating" @click="handleCreate">创建</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onBeforeUnmount, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import api from '../api'
import { confirmDiscardChanges, stableSnapshot } from '../utils/unsavedChanges'

const router = useRouter()
const loading = ref(false)
const creating = ref(false)
const viewMode = ref('table')
const opportunities = ref([])
const total = ref(0)
const stages = ref([])
const showCreateDialog = ref(false)
const createFormRef = ref(null)

const filters = reactive({ keyword: '', stage: '' })
const pagination = reactive({ page: 1, page_size: 50 })
let searchTimer = null

const createForm = reactive({
  name: '',
  customer_name: '',
  stage: 'new',
  expected_amount: null,
  success_rate: null,
  expected_close_date: null,
  requirement_description: '',
})
const createInitialSnapshot = ref(stableSnapshot(createForm))

function createFormSnapshot() {
  return stableSnapshot(createForm)
}

function openCreateDialog() {
  resetCreateForm()
  showCreateDialog.value = true
}

function hasUnsavedCreateChanges() {
  return createFormSnapshot() !== createInitialSnapshot.value
}

async function requestCloseCreateDialog() {
  if (creating.value) return
  if (hasUnsavedCreateChanges() && !(await confirmDiscardChanges())) return
  showCreateDialog.value = false
}

async function beforeCloseCreateDialog(done) {
  if (creating.value) return
  if (hasUnsavedCreateChanges() && !(await confirmDiscardChanges())) return
  done()
}

const createRules = {
  name: [{ required: true, message: '请输入商机名称' }],
  customer_name: [{ required: true, message: '请输入终端客户名称' }],
}

const stageLabels = {
  new: '线索池',
  following: '在跟线索',
  confirmed: '确认商机',
  solution_design: '方案渗透',
  bidding: '招标攻坚',
  bid_won: '中标确认',
  contract_signed: '合同签订',
  lost: '失败/放弃',
  paused: '暂停',
}

function stageLabel(key) {
  return stageLabels[key] || key
}

function stageTag(key) {
  const map = {
    new: 'info',
    following: '',
    confirmed: 'success',
    solution_design: 'primary',
    bidding: 'warning',
    bid_won: 'success',
    contract_signed: 'success',
    lost: 'danger',
    paused: 'info',
  }
  return map[key] || ''
}

function getByStage(key) {
  return opportunities.value.filter(o => o.stage === key)
}

function getCount(key) {
  return getByStage(key).length
}

function formatPrice(val) {
  if (val == null) return '--'
  return Number(val).toLocaleString('zh-CN', { minimumFractionDigits: 2 })
}

function formatDate(d) {
  if (!d) return '--'
  return d.substring(0, 10)
}

async function loadStages() {
  try {
    const res = await api.get('/opportunities/stages')
    stages.value = res.data || []
  } catch {}
}

async function loadOpportunities() {
  loading.value = true
  try {
    const params = { page: pagination.page, page_size: pagination.page_size }
    if (filters.keyword) params.keyword = filters.keyword
    if (filters.stage) params.stage = filters.stage
    const res = await api.get('/opportunities', { params })
    opportunities.value = (res.data.items || []).sort((a, b) => (b.updated_at || '').localeCompare(a.updated_at || ''))
    total.value = res.data.total || 0
  } finally {
    loading.value = false
  }
}

function cleanForm(data) {
  const cleaned = {}
  for (const [key, value] of Object.entries(data)) {
    if (value === '' || value === undefined) {
      cleaned[key] = null
    } else if (value instanceof Date) {
      cleaned[key] = value.toISOString().substring(0, 10)
    } else {
      cleaned[key] = value
    }
  }
  return cleaned
}

async function handleCreate() {
  const valid = await createFormRef.value?.validate().catch(() => false)
  if (!valid) return
  creating.value = true
  try {
    await api.post('/opportunities', cleanForm(createForm))
    ElMessage.success('商机创建成功')
    showCreateDialog.value = false
    loadOpportunities()
  } finally {
    creating.value = false
  }
}

function resetCreateForm() {
  Object.assign(createForm, {
    name: '',
    customer_name: '',
    stage: 'new',
    expected_amount: null,
    success_rate: null,
    expected_close_date: null,
    requirement_description: '',
  })
  createInitialSnapshot.value = createFormSnapshot()
  createFormRef.value?.clearValidate()
}

function search() {
  if (searchTimer) {
    clearTimeout(searchTimer)
    searchTimer = null
  }
  pagination.page = 1
  loadOpportunities()
}

function scheduleSearch() {
  if (searchTimer) clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    searchTimer = null
    search()
  }, 220)
}

function goDetail(row) {
  router.push(`/opportunity/${row.id}`)
}

onMounted(() => {
  loadStages()
  loadOpportunities()
})

onBeforeUnmount(() => {
  if (searchTimer) clearTimeout(searchTimer)
})
</script>

<style scoped>
.opportunity-list { max-width: 1400px; }
.toolbar-card { margin-bottom: 16px; }
.list-actions { display: flex; justify-content: flex-end; }
.opportunity-table :deep(.el-table__header th.el-table__cell) { height: 72px; vertical-align: top; }
.opportunity-table :deep(.el-table__header th.el-table__cell > .cell) { position: relative; min-height: 56px; padding-top: 2px; }
.column-filter { position: absolute; right: 0; bottom: 0; left: 0; width: 100%; }
.column-filter :deep(.el-input__wrapper),
.column-filter :deep(.el-select__wrapper) { min-height: 27px; border-radius: 5px; background: #fff; box-shadow: 0 0 0 1px #d8e0e9 inset; }
.column-filter :deep(.el-input__inner),
.column-filter :deep(.el-select__selected-item) { font-size: 11px; font-weight: 500; }
.kanban-board { display: flex; gap: 12px; overflow-x: auto; padding-bottom: 12px; }
.kanban-column {
  min-width: 260px; max-width: 280px; flex-shrink: 0;
  background: #f5f7fa; border-radius: 8px; padding: 12px;
}
.kanban-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.kanban-title { font-weight: 600; color: #303133; }
.kanban-items { min-height: 200px; }
.kanban-card {
  background: #fff; border-radius: 6px; padding: 12px; margin-bottom: 8px;
  cursor: pointer; box-shadow: 0 2px 4px rgba(0,0,0,.06);
  transition: all .2s;
}
.kanban-card:hover { box-shadow: 0 4px 12px rgba(0,0,0,.12); transform: translateY(-2px); }
.kanban-card h5 { margin: 0 0 8px; font-size: 14px; color: #303133; }
.kanban-customer { margin: 0 0 8px; font-size: 12px; color: #909399; }
.kanban-meta { display: flex; justify-content: space-between; align-items: center; font-size: 12px; color: #606266; }
.pagination-wrapper { margin-top: 16px; display: flex; justify-content: flex-end; }
</style>
