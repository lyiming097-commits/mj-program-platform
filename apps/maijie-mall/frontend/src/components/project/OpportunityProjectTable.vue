<script setup>
import { computed, shallowRef, watch } from 'vue'
import { Clock3, Pencil, Pin, Search, Trash2, UserRound } from 'lucide-vue-next'
import { CRM_OPPORTUNITY_STATUS_FAILED, isHistoricalOpportunity } from '../../utils/opportunity'
import { matchesSearch } from '../../utils/search'

const props = defineProps({
  opportunities: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
  keyword: { type: String, default: '' },
  stageLabels: { type: Object, default: () => ({}) },
  currentUserId: { type: [Number, String], default: 0 },
  canManage: { type: Boolean, default: false },
  showActions: { type: Boolean, default: true },
})

const emit = defineEmits(['update:keyword', 'select', 'edit', 'delete'])
const stageFilter = shallowRef('all')
const statusTab = shallowRef('active')
const ownerFilter = shallowRef('')
const orderTypeFilter = shallowRef('all')
const solutionFilter = shallowRef('all')
const tablePage = shallowRef(1)
const TABLE_PAGE_SIZE = 50

const crmStageLabels = [
  '在跟线索',
  '确认商机',
  '方案渗透',
  '标前准备',
  '挂网投标',
  '中标确认',
  '项目待审',
  '项目签订',
  // Keep historical labels visible while old snapshots are being migrated.
  '线索池',
  '合同待审',
  '合同签订',
  '失败/放弃',
  '暂停',
  '采购预公告池',
  '采购结果池',
]

const projectStatusTabs = [
  { value: 'active', label: '进行中' },
  { value: 'completed', label: '已完成' },
  { value: 'failed', label: '失败/放弃' },
]

const compatibilityStageLabels = {
  contract_review: '项目待审',
  project_review: '项目待审',
  project_signed: '项目签订',
}

function rawStageLabelOf(opportunity) {
  const stage = String(opportunity?.stage || '').trim()
  return props.stageLabels[stage] || compatibilityStageLabels[stage] || stage || '未设置'
}

function stageLabelOf(opportunity) {
  return rawStageLabelOf(opportunity)
}

function statusLabelOf(opportunity) {
  const crmStatus = String(opportunity?.crm_status || '').trim()
  if (crmStatus === CRM_OPPORTUNITY_STATUS_FAILED || rawStageLabelOf(opportunity) === CRM_OPPORTUNITY_STATUS_FAILED) {
    return CRM_OPPORTUNITY_STATUS_FAILED
  }
  return crmStatus || '进行中'
}

function matchesStageFilter(opportunity) {
  // CRM can retain the last business stage while marking the project failed.
  // Treat the synthetic failure option as a status filter so those projects
  // remain reachable from the stage dropdown.
  if (stageFilter.value === CRM_OPPORTUNITY_STATUS_FAILED) {
    return projectStatusOf(opportunity) === 'failed'
  }
  return stageFilter.value === 'all' || stageLabelOf(opportunity) === stageFilter.value
}

function projectStatusOf(opportunity) {
  if (statusLabelOf(opportunity) === CRM_OPPORTUNITY_STATUS_FAILED) return 'failed'
  const stage = stageLabelOf(opportunity)
  if (['已签合同', '合同签订', '项目签订'].includes(stage) || ['contract_signed', 'project_signed'].includes(String(opportunity?.stage || '').trim())) {
    return 'completed'
  }
  return 'active'
}

const stageOptions = computed(() => {
  const labels = new Set(crmStageLabels)
  props.opportunities.forEach((opportunity) => {
    labels.add(stageLabelOf(opportunity))
  })
  return [...labels].map(label => ({ value: label, label }))
})

const orderTypeOptions = computed(() => [...new Set(
  props.opportunities.map(item => String(item.order_type || '').trim()).filter(Boolean),
)].map(value => ({ value, label: value })))

const filteredOpportunities = computed(() => {
  const keyword = props.keyword
  const owner = ownerFilter.value
  return props.opportunities.filter((opportunity) => {
    if (!matchesStageFilter(opportunity)) return false
    if (!matchesSearch(owner, opportunity.owner_name)) return false
    if (orderTypeFilter.value !== 'all' && String(opportunity.order_type || '').trim() !== orderTypeFilter.value) return false
    const hasSolution = Number(opportunity.solution_count || 0) > 0
    if (solutionFilter.value === 'ready' && !hasSolution) return false
    if (solutionFilter.value === 'empty' && hasSolution) return false
    return matchesSearch(keyword, [
      opportunity.name,
      opportunity.customer_name,
    ])
  })
})

const visibleOpportunities = computed(() => filteredOpportunities.value.filter(
  opportunity => projectStatusOf(opportunity) === statusTab.value,
))

const visibleAmountTotal = computed(() => visibleOpportunities.value.reduce(
  (total, opportunity) => total + (Number(displayAmount(opportunity)) || 0),
  0,
))

const pagedOpportunities = computed(() => {
  const start = (tablePage.value - 1) * TABLE_PAGE_SIZE
  return visibleOpportunities.value.slice(start, start + TABLE_PAGE_SIZE)
})

watch(
  [() => props.keyword, stageFilter, statusTab, ownerFilter, orderTypeFilter, solutionFilter],
  () => { tablePage.value = 1 },
)

watch(() => visibleOpportunities.value.length, (total) => {
  const lastPage = Math.max(1, Math.ceil(total / TABLE_PAGE_SIZE))
  if (tablePage.value > lastPage) tablePage.value = lastPage
})

function formatMoney(value) {
  const amount = Number(value)
  if (!Number.isFinite(amount)) return '--'
  return `¥${amount.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

function formatDate(value) {
  if (!value) return '--'
  return new Date(value).toLocaleDateString('zh-CN')
}

function openRow(opportunity) {
  emit('select', opportunity)
}

function canDeleteOpportunity(opportunity) {
  return Boolean(
    opportunity?.is_local === true
    && Number(opportunity?.created_by_id || 0) === Number(props.currentUserId || 0)
    && Number(props.currentUserId || 0) > 0,
  )
}

function canEditOpportunity(opportunity) {
  return Boolean(
    opportunity?.is_local === true
    && (
      props.canManage
      || Number(opportunity?.owner_id || 0) === Number(props.currentUserId || 0)
      || Number(opportunity?.created_by_id || 0) === Number(props.currentUserId || 0)
    )
    && Number(props.currentUserId || 0) > 0,
  )
}

function solutionState(opportunity) {
  return Number(opportunity.solution_count || 0) > 0
    ? { label: '已创建', tone: 'ready' }
    : { label: '未创建', tone: 'empty' }
}

const statusCounts = computed(() => {
  const counts = { active: 0, completed: 0, failed: 0 }
  filteredOpportunities.value.forEach((opportunity) => { counts[projectStatusOf(opportunity)] += 1 })
  return counts
})

function displayAmount(opportunity) {
  return opportunity?.solution_amount ?? opportunity?.expected_amount
}

function hasSolutionAmount(opportunity) {
  return opportunity?.solution_amount !== null && opportunity?.solution_amount !== undefined
}
</script>

<template>
  <section class="opportunity-board" aria-label="商机列表">
    <nav class="project-status-tabs" role="tablist" aria-label="项目状态">
      <button
        v-for="tab in projectStatusTabs"
        :key="tab.value"
        type="button"
        role="tab"
        :aria-selected="statusTab === tab.value"
        class="project-status-tab"
        :class="{ active: statusTab === tab.value, failed: tab.value === 'failed' }"
        @click="statusTab = tab.value"
      >
        <span>{{ tab.label }}</span>
        <b>{{ statusCounts[tab.value] }}</b>
      </button>
    </nav>
    <div class="table-scroll" v-loading="loading">
      <table class="opportunity-table">
        <thead>
          <tr>
            <th>商机与客户</th>
            <th>阶段</th>
            <th>负责人</th>
            <th>订单类型</th>
            <th>预计金额</th>
            <th>方案</th>
            <th>更新时间</th>
            <th v-if="showActions" class="actions-heading">操作</th>
          </tr>
          <tr class="table-filter-row">
            <th>
              <label class="column-search">
                <Search :size="13" aria-hidden="true" />
                <input
                  :value="keyword"
                  type="search"
                  placeholder="搜索商机或客户"
                  aria-label="搜索商机或客户"
                  @input="emit('update:keyword', $event.target.value)"
                />
              </label>
            </th>
            <th>
              <el-select v-model="stageFilter" class="column-select" aria-label="筛选商机阶段">
                <el-option label="全部阶段" value="all" />
                <el-option
                  v-for="option in stageOptions"
                  :key="option.value"
                  :label="option.label"
                  :value="option.value"
                />
              </el-select>
            </th>
            <th>
              <label class="column-search">
                <Search :size="13" aria-hidden="true" />
                <input v-model="ownerFilter" type="search" placeholder="搜索负责人" aria-label="搜索负责人" />
              </label>
            </th>
            <th>
              <el-select v-model="orderTypeFilter" class="column-select" aria-label="筛选订单类型">
                <el-option label="全部类型" value="all" />
                <el-option
                  v-for="option in orderTypeOptions"
                  :key="option.value"
                  :label="option.label"
                  :value="option.value"
                />
              </el-select>
            </th>
            <th class="amount-total-cell">
              <div class="amount-total" aria-label="当前筛选结果预计金额合计">
                <span>合计</span>
                <strong>{{ formatMoney(visibleAmountTotal) }}</strong>
              </div>
            </th>
            <th>
              <el-select v-model="solutionFilter" class="column-select" aria-label="筛选方案状态">
                <el-option label="全部方案" value="all" />
                <el-option label="已创建" value="ready" />
                <el-option label="未创建" value="empty" />
              </el-select>
            </th>
            <th class="filter-placeholder" aria-hidden="true"></th>
            <th v-if="showActions" class="actions-heading filter-placeholder" aria-hidden="true"></th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="opportunity in pagedOpportunities"
            :key="opportunity.id"
            tabindex="0"
            :class="{ 'is-history': isHistoricalOpportunity(opportunity) }"
            @click="openRow(opportunity)"
            @keydown.enter="openRow(opportunity)"
          >
            <td class="opportunity-identity">
              <div class="opportunity-name-line">
                <span v-if="opportunity.is_pinned" class="pin-mark"><Pin :size="12" /></span>
                <strong>{{ opportunity.name }}</strong>
              </div>
              <small>{{ opportunity.customer_name || '未填写客户' }}</small>
            </td>
            <td>
              <span class="stage-badge">{{ stageLabelOf(opportunity) }}</span>
            </td>
            <td>
              <span class="person-cell"><UserRound :size="14" />{{ opportunity.owner_name || '未分配' }}</span>
            </td>
            <td class="muted-cell">{{ opportunity.order_type || '--' }}</td>
            <td
              class="money-cell"
              :class="hasSolutionAmount(opportunity) ? 'is-solution' : 'is-crm'"
              :title="hasSolutionAmount(opportunity) ? '方案最终金额：业务员出厂价合计' : 'CRM 导入金额'"
            >
              <span>{{ formatMoney(displayAmount(opportunity)) }}</span>
            </td>
            <td class="solution-cell">
              <span class="solution-state" :class="solutionState(opportunity).tone">
                {{ solutionState(opportunity).label }}
              </span>
            </td>
            <td>
              <span class="date-cell"><Clock3 :size="13" />{{ formatDate(opportunity.updated_at) }}</span>
            </td>
            <td v-if="showActions" class="actions-cell">
              <el-tooltip v-if="canEditOpportunity(opportunity)" content="编辑项目" placement="top">
                <button
                  type="button"
                  class="edit-project-button"
                  data-ai-action="edit-project"
                  :aria-label="`编辑项目 ${opportunity.name || ''}`"
                  @click.stop="emit('edit', opportunity)"
                >
                  <Pencil :size="15" aria-hidden="true" />
                </button>
              </el-tooltip>
              <el-tooltip v-if="canDeleteOpportunity(opportunity)" content="删除项目" placement="top">
                <button
                  type="button"
                  class="delete-project-button"
                  data-ai-action="delete-project"
                  :aria-label="`删除项目 ${opportunity.name || ''}`"
                  @click.stop="emit('delete', opportunity)"
                >
                  <Trash2 :size="15" aria-hidden="true" />
                </button>
              </el-tooltip>
              <span v-if="!canEditOpportunity(opportunity) && !canDeleteOpportunity(opportunity)" class="actions-placeholder" aria-hidden="true">--</span>
            </td>
          </tr>
          <tr v-if="!visibleOpportunities.length && !loading" class="empty-row">
            <td :colspan="showActions ? 8 : 7">{{ keyword.trim() ? '没有找到匹配商机' : '当前范围暂无商机' }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <footer class="board-footer">
      <span>共 {{ visibleOpportunities.length }} 条</span>
      <el-pagination
        v-if="visibleOpportunities.length > TABLE_PAGE_SIZE"
        v-model:current-page="tablePage"
        :page-size="TABLE_PAGE_SIZE"
        :total="visibleOpportunities.length"
        layout="prev, pager, next"
        background
        small
      />
      <span v-else>点击任意一行进入商机工作台</span>
    </footer>
  </section>
</template>

<style scoped>
.opportunity-board {
  min-height: 0;
  display: flex;
  flex: 1;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid #dbe5ef;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 2px 8px rgba(15, 47, 84, 0.05);
}

.project-status-tabs {
  min-height: 48px;
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 8px;
  padding: 7px 12px;
  border-bottom: 1px solid #e2e8f0;
  background: #fbfdff;
}

.project-status-tab {
  min-width: 92px;
  height: 32px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  padding: 0 13px;
  border: 1px solid transparent;
  border-radius: 6px;
  color: #64748b;
  background: transparent;
  font-size: 12px;
  font-weight: 800;
  cursor: pointer;
  transition: border-color .16s ease, color .16s ease, background-color .16s ease;
}

.project-status-tab:hover { border-color: #cbd5e1; color: #334155; background: #f1f5f9; }
.project-status-tab:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
.project-status-tab.active { border-color: #bfdbfe; color: #1d4ed8; background: #eff6ff; }
.project-status-tab.active.failed { border-color: #fecaca; color: #b91c1c; background: #fef2f2; }
.project-status-tab b { min-width: 18px; color: inherit; font-size: 11px; font-variant-numeric: tabular-nums; }

.table-scroll {
  min-height: 0;
  flex: 1;
  overflow: auto;
  scrollbar-color: #94a3b8 transparent;
  scrollbar-width: thin;
}
.table-scroll::-webkit-scrollbar { height: 3px !important; }
.table-scroll::-webkit-scrollbar-button { width: 0 !important; height: 0 !important; display: none !important; }
.table-scroll::-webkit-scrollbar-track { background: transparent !important; }
.table-scroll::-webkit-scrollbar-thumb { border-radius: 2px; background: #94a3b8 !important; }

.opportunity-table {
  width: 100%;
  min-width: 1160px;
  border-collapse: separate;
  border-spacing: 0;
  table-layout: fixed;
  text-align: left;
}

.opportunity-table th {
  position: sticky;
  top: 0;
  z-index: 2;
  height: 42px;
  padding: 0 14px;
  border-right: 1px solid #e4ecf4;
  border-bottom: 1px solid #cfdeec;
  color: #3f5874;
  background: #f1f6fb;
  font-size: 12px;
  font-weight: 800;
}

.table-filter-row th {
  top: 42px;
  height: 38px;
  padding: 5px 8px;
  background: #fff;
}

.column-search {
  display: flex;
  height: 27px;
  align-items: center;
  gap: 6px;
  border: 1px solid #d8e0e9;
  border-radius: 5px;
  padding: 0 7px;
  color: #94a3b8;
  background: #fff;
}

.column-search:focus-within { border-color: #93c5fd; box-shadow: 0 0 0 2px #dbeafe; }
.column-search input { min-width: 0; flex: 1; border: 0; outline: 0; color: #334155; background: transparent; font-size: 11px; }
.column-select { width: 100%; }
.column-select :deep(.el-select__wrapper) { min-height: 27px; border-radius: 5px; box-shadow: 0 0 0 1px #d8e0e9 inset; }
.column-select :deep(.el-select__selected-item) { color: #475569; font-size: 11px; font-weight: 650; }
.amount-total-cell { text-align: right; }
.amount-total {
  display: flex;
  height: 27px;
  align-items: center;
  justify-content: flex-end;
  gap: 5px;
  overflow: hidden;
  padding: 0 7px;
  border: 1px solid #d8e0e9;
  border-radius: 5px;
  color: #7b8da3;
  background: #f8fafc;
  font-size: 10px;
  white-space: nowrap;
}
.amount-total strong {
  overflow: hidden;
  color: #334155;
  font-family: 'Cascadia Code', Consolas, monospace;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  text-overflow: ellipsis;
}

.opportunity-table th:first-child { width: 24%; }
.opportunity-table th:nth-child(2) { width: 12%; }
.opportunity-table th:nth-child(3) { width: 12%; }
.opportunity-table th:nth-child(4) { width: 11%; }
.opportunity-table th:nth-child(5) { width: 14%; text-align: right; }
.opportunity-table th:nth-child(6) { width: 10%; text-align: center; }
.opportunity-table th:nth-child(7) { width: 10%; }
.opportunity-table th:nth-child(8) { width: 9%; border-right: 0; text-align: center; }
.opportunity-table th:last-child { border-right: 0; }

.opportunity-table td {
  height: 66px;
  padding: 9px 14px;
  border-right: 1px solid #e8eef5;
  border-bottom: 1px solid #e8eef5;
  color: #334155;
  background: inherit;
  font-size: 12px;
  vertical-align: middle;
}

.opportunity-table td:last-child { border-right: 0; }
.opportunity-table tbody tr { cursor: pointer; background: #fff; transition: background 160ms ease, box-shadow 160ms ease; }
.opportunity-table tbody tr:nth-child(even) { background: #fbfdff; }
.opportunity-table tbody tr:hover { background: #f3f8fe; }
.opportunity-table tbody tr:focus-visible { outline: 2px solid #3b82f6; outline-offset: -2px; }
.opportunity-table tbody tr.is-history { background: #fafafa; }

.opportunity-name-line { min-width: 0; display: flex; align-items: center; gap: 7px; }
.opportunity-name-line strong { overflow: hidden; color: #155eef; font-size: 13px; font-weight: 750; text-overflow: ellipsis; white-space: nowrap; }
.opportunity-identity small { display: block; overflow: hidden; margin-top: 5px; color: #64748b; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.pin-mark { width: 20px; height: 20px; display: grid; flex: 0 0 20px; place-items: center; border-radius: 5px; color: #2563eb; background: #eaf2ff; }

.stage-badge { display: inline-flex; min-height: 24px; align-items: center; padding: 0 8px; border: 1px solid #cfe0f5; border-radius: 5px; color: #315a88; background: #f4f8fd; font-size: 11px; font-weight: 700; }
.status-badge { display: inline-flex; min-height: 24px; align-items: center; padding: 0 8px; border: 1px solid #dbe5ef; border-radius: 5px; font-size: 11px; font-weight: 750; white-space: nowrap; }
.status-badge.active { border-color: #bbf7d0; color: #15803d; background: #f0fdf4; }
.status-badge.failed { border-color: #fecaca; color: #b91c1c; background: #fef2f2; }
.person-cell, .date-cell { display: inline-flex; align-items: center; gap: 6px; color: #52677f; white-space: nowrap; }
.muted-cell, .date-cell { color: #64748b; }
.money-cell { text-align: right; font-family: 'Cascadia Code', Consolas, monospace; font-size: 12px !important; font-weight: 700; font-variant-numeric: tabular-nums; }
.money-cell.is-crm { color: #94a3b8 !important; }
.money-cell.is-solution { color: #1f2937 !important; }
.solution-cell { text-align: center; }
.solution-state { display: inline-flex; min-height: 24px; align-items: center; padding: 0 8px; border-radius: 5px; font-size: 11px; font-weight: 700; white-space: nowrap; }
.solution-state.ready { border: 1px solid #bfdbfe; color: #1d4ed8; background: #eff6ff; }
.solution-state.empty { border: 1px solid #e2e8f0; color: #94a3b8; background: #f8fafc; }

.actions-heading,
.actions-cell { text-align: center; }
.edit-project-button,
.delete-project-button {
  width: 30px;
  height: 30px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  border: 1px solid #fecaca;
  border-radius: 6px;
  color: #dc2626;
  background: #fff7f7;
  cursor: pointer;
  transition: color .16s ease, background-color .16s ease, border-color .16s ease;
}
.edit-project-button {
  border-color: #bfdbfe;
  color: #2563eb;
  background: #eff6ff;
}
.edit-project-button:hover {
  border-color: #60a5fa;
  color: #1d4ed8;
  background: #dbeafe;
}
.delete-project-button:hover {
  border-color: #f87171;
  color: #b91c1c;
  background: #fee2e2;
}
.edit-project-button:focus-visible,
.delete-project-button:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 2px;
}
.actions-cell { white-space: nowrap; }
.actions-cell > * + * { margin-left: 5px; }
.actions-placeholder { color: #cbd5e1; font-size: 11px; }

.empty-row td { height: 180px; color: #94a3b8; text-align: center; cursor: default; }
.board-footer { min-height: 46px; display: flex; flex: 0 0 auto; align-items: center; justify-content: space-between; gap: 12px; padding: 0 14px; border-top: 1px solid #e2e8f0; color: #7b8da3; background: #fbfdff; font-size: 11px; }
.board-footer :deep(.el-pagination) { flex-wrap: wrap; justify-content: flex-end; }

@media (max-width: 820px) {
  .opportunity-table { min-width: 1160px; }
}
</style>
