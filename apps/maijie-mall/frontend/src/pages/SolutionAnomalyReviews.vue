<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { RefreshCw } from '@lucide/vue'
import api from '../api'
import ProjectWorkspaceTabs from '../components/ProjectWorkspaceTabs.vue'
import SolutionAnomalyReviewDialog from '../components/solution/SolutionAnomalyReviewDialog.vue'

const route = useRoute()
const router = useRouter()
const rows = ref([])
const total = ref(0)
const loading = ref(false)
const error = ref('')
const keyword = ref(String(route.query.q || ''))
const open = ref(false)
const selectedId = ref(null)
const limit = 25
let sequence = 0
const statuses = [
  { value: 'pending', label: '待审核' },
  { value: 'confirmed_normal', label: '已确认非异常' },
  { value: 'invalidated', label: '审核已失效' },
  { value: 'revoked', label: '已撤销' },
  { value: 'all', label: '全部记录' },
]
const status = computed(() => statuses.some(item => item.value === route.query.status) ? route.query.status : 'pending')
const code = computed(() => String(route.query.anomalyCode || ''))
const page = computed(() => Math.max(1, Number.parseInt(route.query.page, 10) || 1))
const statusLabel = value => statuses.find(item => item.value === value)?.label || value
const formatTime = value => value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '—'

function filter(values) {
  const query = { ...route.query, page: undefined, ...values }
  for (const key of Object.keys(query)) if (!query[key]) delete query[key]
  router.replace({ path: '/projects/anomaly-reviews', query })
}
async function load() {
  const current = ++sequence
  loading.value = true
  error.value = ''
  try {
    const response = await api.get('/solution-anomaly-reviews', { params: {
      status: status.value, anomalyCode: code.value, q: route.query.q || '',
      projectId: route.query.projectId || '', crmOpportunityId: route.query.crmOpportunityId || '',
      limit, offset: (page.value - 1) * limit,
    } })
    if (current !== sequence) return
    rows.value = response.data.items
    total.value = response.data.total
    if (!rows.value.length && page.value > 1 && total.value <= (page.value - 1) * limit) {
      filter({ page: String(Math.max(1, Math.ceil(total.value / limit))) })
    }
  } catch (e) {
    if (current === sequence) {
      rows.value = []
      error.value = e?.response?.data?.message || e?.message || '异常列表读取失败，请重试'
    }
  } finally { if (current === sequence) loading.value = false }
}
function view(row) {
  selectedId.value = row.solutionId
  open.value = true
}
watch(() => route.fullPath, () => {
  if (route.path !== '/projects/anomaly-reviews') return
  keyword.value = String(route.query.q || '')
  load()
}, { immediate: true })
onBeforeUnmount(() => { sequence++ })
</script>

<template>
  <div class="solution-anomaly-page">
    <ProjectWorkspaceTabs />
    <header class="anomaly-page-heading">
      <div><h1>异常审核</h1><p>各岗位独立维护说明，方案变化后仍保留；每次修改可追溯。</p></div>
      <el-button :disabled="loading" @click="load"><RefreshCw :size="15" aria-hidden="true" />刷新</el-button>
    </header>
    <section class="anomaly-list" aria-label="方案异常审核列表" :aria-busy="loading">
      <form class="anomaly-filters" @submit.prevent="filter({ q: keyword.trim() })">
        <el-radio-group :model-value="status" aria-label="审核状态" @change="filter({ status: $event })">
          <el-radio-button v-for="item in statuses" :key="item.value" :value="item.value">{{ item.label }}</el-radio-button>
        </el-radio-group>
        <div class="anomaly-search">
          <el-select :model-value="code" clearable placeholder="全部异常类型" aria-label="异常类型" @change="filter({ anomalyCode: $event })">
            <el-option label="A1 缺失" value="A1_MISSING" />
            <el-option label="商品未匹配" value="PRODUCT_UNMATCHED" />
            <el-option label="毛利异常" value="GROSS_MARGIN_ABNORMAL" />
          </el-select>
          <el-input v-model="keyword" placeholder="搜索项目、方案、客户或负责人" clearable aria-label="搜索异常方案" @clear="filter({ q: '' })" />
          <el-button native-type="submit">搜索</el-button>
        </div>
      </form>
      <p v-if="loading" role="status" class="anomaly-list-message">正在读取异常方案…</p>
      <div v-if="error" role="alert" class="anomaly-list-error">{{ error }} <el-button @click="load">重试</el-button></div>
      <el-table v-else :data="rows" stripe empty-text="当前筛选条件下没有异常审核记录" class="anomaly-table" aria-label="方案异常审核记录">
        <el-table-column label="项目 / 客户" min-width="220"><template #default="{ row }"><strong>{{ row.projectName }}</strong><div class="secondary">{{ row.customerName }}</div></template></el-table-column>
        <el-table-column label="方案版本" min-width="175"><template #default="{ row }">{{ row.solutionName }}<div class="secondary">V{{ row.versionNo }} · {{ row.isCurrent ? '当前生效' : '历史版本' }}</div></template></el-table-column>
        <el-table-column prop="ownerName" label="负责人" min-width="100" />
        <el-table-column label="系统异常" min-width="180"><template #default="{ row }">{{ row.rawAnomalyReasons.join('、') || '—' }}<div class="secondary">{{ row.anomalyItemCount }} 项产品</div></template></el-table-column>
        <el-table-column label="审核状态" min-width="130"><template #default="{ row }"><el-tag :type="row.status === 'confirmed_normal' ? 'success' : 'warning'">{{ statusLabel(row.status) }}</el-tag></template></el-table-column>
        <el-table-column label="审核人 / 时间" min-width="185"><template #default="{ row }">{{ row.review?.reviewerName || '—' }}<div v-if="row.review" class="secondary">{{ formatTime(row.review.reviewedAt) }}</div></template></el-table-column>
        <el-table-column label="操作" fixed="right" width="140"><template #default="{ row }"><el-button link type="primary" :aria-label="`${row.projectName} V${row.versionNo} ${row.canConfirm ? '填写说明' : '查看说明'}`" @click="view(row)">{{ row.canConfirm ? '填写说明' : '查看说明' }}</el-button></template></el-table-column>
      </el-table>
      <footer class="anomaly-pagination"><span role="status">共 {{ total }} 个方案版本</span><el-pagination :current-page="page" :page-size="limit" :total="total" layout="prev, pager, next" @current-change="filter({ page: String($event) })" /></footer>
    </section>
    <SolutionAnomalyReviewDialog v-model="open" :solution-id="selectedId" @reviewed="load" />
  </div>
</template>

<style scoped>
.solution-anomaly-page { display: grid; gap: 16px; min-width: 0; color: var(--el-text-color-primary); }
.anomaly-page-heading { display: flex; align-items: center; justify-content: space-between; gap: 16px; }
.anomaly-page-heading h1 { margin: 0; font-size: 18px; font-weight: 700; }
.anomaly-page-heading p { margin: 6px 0 0; font-size: 13px; color: var(--el-text-color-secondary); }
.anomaly-page-heading .el-button { gap: 6px; }
.anomaly-list { min-width: 0; border: 1px solid var(--el-border-color); border-radius: var(--el-border-radius-base); background: var(--el-bg-color); overflow: hidden; }
.anomaly-filters { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; padding: 16px; }
.anomaly-search { display: flex; flex: 1; gap: 8px; min-width: 400px; }
.anomaly-search .el-select { width: 160px; flex-shrink: 0; }
.anomaly-search .el-input { flex: 1; min-width: 180px; }
.anomaly-table { width: 100%; font-size: 13px; }
.secondary { margin-top: 4px; color: var(--el-text-color-secondary); font-size: 12px; }
.anomaly-pagination { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 12px 16px; border-top: 1px solid var(--el-border-color); font-size: 13px; }
.anomaly-list-message, .anomaly-list-error { padding: 0 16px; font-size: 13px; }
.anomaly-list-error { color: var(--el-color-danger); }
</style>
