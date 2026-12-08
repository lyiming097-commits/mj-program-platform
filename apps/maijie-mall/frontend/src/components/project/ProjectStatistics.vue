<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { BarChart, LineChart, PieChart } from 'echarts/charts'
import {
  AriaComponent,
  GridComponent,
  LegendComponent,
  TooltipComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import {
  BadgeDollarSign,
  BarChart3,
  BriefcaseBusiness,
  CircleHelp,
  CircleDollarSign,
  Package,
  Percent,
  RefreshCw,
  TrendingUp,
} from '@lucide/vue'
import api from '../../api'
import { useAuthStore } from '../../stores/auth'
import { readListCache, writeListCache } from '../../utils/listCache'

use([
  BarChart,
  LineChart,
  PieChart,
  GridComponent,
  AriaComponent,
  LegendComponent,
  TooltipComponent,
  CanvasRenderer,
])

const PERIOD_OPTIONS = [
  { value: 'month', label: '本月' },
  { value: 'quarter', label: '本季度' },
  { value: 'year', label: '本年' },
  { value: 'last12', label: '近12个月' },
  { value: 'all', label: '全部' },
]
const TREND_OPTIONS = [
  { value: 'amount', label: '新增金额' },
  { value: 'quantity', label: '新增销量' },
  { value: 'projects', label: '新增项目数' },
]
const PRODUCT_RANK_OPTIONS = [
  { value: 'quantity', label: '销量' },
  { value: 'sales_amount', label: '销售额' },
  { value: 'profit_amount', label: '利润' },
]
const BUSINESS_RANK_OPTIONS = [
  { value: 'project_count', label: '项目数' },
  { value: 'sales_amount', label: '销售额' },
  { value: 'profit_amount', label: '利润' },
]
const PRODUCT_RANK_LIMIT_OPTIONS = [5, 10, 15, 20, 30]
const STATISTICS_CACHE_MAX_AGE = 10 * 60 * 1000
const STATISTICS_CACHE_VERSION = 'v2'
const COLORS = Object.freeze({
  blue: '#2563eb',
  green: '#059669',
  amber: '#d97706',
  red: '#dc2626',
  cyan: '#0891b2',
  violet: '#7c3aed',
  slate: '#64748b',
})
const CHART_COLORS = [COLORS.blue, COLORS.green, COLORS.amber, COLORS.violet, COLORS.cyan, COLORS.red]
const EMPTY_SUMMARY = Object.freeze({
  project_count: 0,
  product_count: 0,
  quantity: 0,
  sales_amount: 0,
  cost_amount: 0,
  profit_amount: 0,
  gross_margin_rate: 0,
  average_project_amount: 0,
})

function localDateText(value) {
  const year = value.getFullYear()
  const month = String(value.getMonth() + 1).padStart(2, '0')
  const day = String(value.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function periodRange(period) {
  const today = new Date()
  const end = localDateText(today)
  if (period === 'all') return []
  if (period === 'month') return [localDateText(new Date(today.getFullYear(), today.getMonth(), 1)), end]
  if (period === 'quarter') {
    const quarterStartMonth = Math.floor(today.getMonth() / 3) * 3
    return [localDateText(new Date(today.getFullYear(), quarterStartMonth, 1)), end]
  }
  if (period === 'last12') {
    return [localDateText(new Date(today.getFullYear() - 1, today.getMonth(), today.getDate())), end]
  }
  return [localDateText(new Date(today.getFullYear(), 0, 1)), end]
}

const filters = reactive({
  dateRange: periodRange('year'),
  ownerId: '',
  orderType: '',
  stage: '',
})
const router = useRouter()
const authStore = useAuthStore()
const activePeriod = ref('year')
const activeTrend = ref('amount')
const activeProductRank = ref('sales_amount')
const activeOwnerRank = ref('sales_amount')
const activeCategoryRank = ref('sales_amount')
const activeOrderTypeRank = ref('sales_amount')
const activeCustomerRank = ref('sales_amount')
const activeStageRank = ref('sales_amount')
const productRankLimit = ref(10)
const loading = ref(false)
const errorMessage = ref('')
const statistics = ref(null)
let requestSequence = 0
let loadTimer = null
let syncTimer = null
let syncRetryCount = 0

const summary = computed(() => statistics.value?.summary || EMPTY_SUMMARY)
const meta = computed(() => statistics.value?.meta || {})
const filterOptions = computed(() => statistics.value?.filter_options || {
  owners: [],
  order_types: [],
  stages: [],
})
const summaryCards = computed(() => [
  {
    key: 'sales', label: '销售额', value: formatMoney(summary.value.sales_amount), icon: BadgeDollarSign, tone: 'blue',
    help: '当前生效方案中，各商品“业务员报价 × 总数量”之和。',
  },
  {
    key: 'profit', label: '利润', value: formatMoney(summary.value.profit_amount), icon: TrendingUp, tone: 'green',
    help: '销售额 - A1成本 - 我方承担的辅助费用。',
  },
  {
    key: 'margin', label: '毛利率', value: formatPercent(summary.value.gross_margin_rate), icon: Percent, tone: 'amber',
    help: '利润 ÷ 销售额 × 100%。',
  },
  {
    key: 'quantity', label: '商品销量', value: formatQuantity(summary.value.quantity), icon: Package, tone: 'cyan',
    help: '产品销售按方案数量统计；项目销售按“单间数量 × 教室数”统计。',
  },
  {
    key: 'projects', label: '已报价项目', value: formatInteger(summary.value.project_count), icon: BriefcaseBusiness, tone: 'violet',
    help: '当前筛选范围内，已有生效方案的项目数量。',
  },
  {
    key: 'average', label: '项目均价', value: formatMoney(summary.value.average_project_amount), icon: CircleDollarSign, tone: 'red',
    help: '销售额 ÷ 已报价项目数。',
  },
])

function formatMoney(value) {
  const number = Number(value)
  if (!Number.isFinite(number)) return '¥0.00'
  return `¥${number.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

function formatCompactMoney(value) {
  const number = Number(value) || 0
  if (Math.abs(number) >= 100000000) return `¥${(number / 100000000).toFixed(1)}亿`
  if (Math.abs(number) >= 10000) return `¥${(number / 10000).toFixed(1)}万`
  return `¥${number.toLocaleString('zh-CN', { maximumFractionDigits: 0 })}`
}

function formatAxisMoney(value) {
  const number = Number(value) || 0
  if (Math.abs(number) >= 100000000) return `${(number / 100000000).toFixed(1)}亿`
  if (Math.abs(number) >= 10000) return `${(number / 10000).toFixed(1)}万`
  return number.toLocaleString('zh-CN', { maximumFractionDigits: 0 })
}

function formatPercent(value) {
  return `${(Number(value) || 0).toFixed(2)}%`
}

function formatQuantity(value) {
  const number = Number(value) || 0
  return number.toLocaleString('zh-CN', { maximumFractionDigits: 3 })
}

function formatInteger(value) {
  return Math.round(Number(value) || 0).toLocaleString('zh-CN')
}

function shorten(value, length = 12) {
  const text = String(value || '')
  return text.length > length ? `${text.slice(0, length)}…` : text
}

function axisBase(type, data = []) {
  return {
    type,
    data,
    axisLine: { lineStyle: { color: '#cbd5e1' } },
    axisTick: { show: false },
    axisLabel: { color: '#64748b', fontSize: 11 },
    splitLine: { lineStyle: { color: '#eef2f7', type: 'dashed' } },
  }
}

function moneyTooltip(params) {
  const rows = Array.isArray(params) ? params : [params]
  const title = rows[0]?.axisValueLabel || rows[0]?.name || ''
  return [title, ...rows.map(row => `${row.marker}${row.seriesName}：${formatMoney(row.value)}`)].join('<br/>')
}

const trendOption = computed(() => {
  const rows = statistics.value?.trend || []
  const common = {
    animationDuration: 260,
    color: CHART_COLORS,
    tooltip: { trigger: 'axis', confine: true },
    grid: { top: 44, right: 24, bottom: 26, left: 24, containLabel: true },
    xAxis: axisBase('category', rows.map(row => row.label)),
    yAxis: axisBase('value'),
  }
  if (activeTrend.value === 'quantity') {
    return {
      ...common,
      tooltip: {
        trigger: 'axis',
        confine: true,
        formatter: params => `${params[0]?.axisValueLabel || ''}<br/>${params[0]?.marker || ''}新增销量：${formatQuantity(params[0]?.value)}`,
      },
      series: [{
        name: '新增销量',
        type: 'line',
        smooth: true,
        symbolSize: 6,
        data: rows.map(row => row.quantity),
        lineStyle: { width: 2.5, color: COLORS.cyan },
        itemStyle: { color: COLORS.cyan },
        areaStyle: { color: 'rgba(8, 145, 178, 0.08)' },
      }],
    }
  }
  if (activeTrend.value === 'projects') {
    return {
      ...common,
      tooltip: {
        trigger: 'axis',
        confine: true,
        formatter: params => `${params[0]?.axisValueLabel || ''}<br/>${params[0]?.marker || ''}新增项目数：${formatInteger(params[0]?.value)}`,
      },
      yAxis: { ...axisBase('value'), minInterval: 1 },
      series: [{
        name: '新增项目数',
        type: 'line',
        smooth: true,
        symbolSize: 6,
        data: rows.map(row => row.project_count),
        lineStyle: { width: 2.5, color: COLORS.violet },
        itemStyle: { color: COLORS.violet },
        areaStyle: { color: 'rgba(124, 58, 237, 0.08)' },
      }],
    }
  }
  return {
    ...common,
    tooltip: { trigger: 'axis', confine: true, formatter: moneyTooltip },
    legend: {
      top: 2,
      right: 8,
      itemWidth: 14,
      itemHeight: 8,
      textStyle: { color: '#475569', fontSize: 12 },
      data: ['新增销售额', '新增利润'],
    },
    yAxis: { ...axisBase('value'), axisLabel: { color: '#64748b', fontSize: 11, formatter: formatAxisMoney } },
    series: [
      {
        name: '新增销售额',
        type: 'line',
        smooth: true,
        symbolSize: 6,
        data: rows.map(row => row.sales_amount),
        lineStyle: { width: 2.5, color: COLORS.blue },
        itemStyle: { color: COLORS.blue },
        areaStyle: { color: 'rgba(37, 99, 235, 0.08)' },
      },
      {
        name: '新增利润',
        type: 'line',
        smooth: true,
        symbolSize: 6,
        data: rows.map(row => row.profit_amount),
        lineStyle: { width: 2.5, color: COLORS.green },
        itemStyle: { color: COLORS.green },
      },
    ],
  }
})

function rankingRows(rows, metric, limit = 10) {
  return [...(rows || [])]
    .sort((left, right) => Number(right[metric] || 0) - Number(left[metric] || 0))
    .slice(0, Number(limit) || 10)
    .reverse()
}

function rankingOption(rows, metric, color, label, options = {}) {
  const limit = Number(options.limit) || 10
  const selected = rankingRows(rows, metric, limit)
  const valueFormatter = metric === 'project_count'
    ? formatInteger
    : metric === 'quantity' ? formatQuantity : formatMoney
  const axisFormatter = metric === 'project_count'
    ? formatInteger
    : metric === 'quantity' ? formatQuantity : formatAxisMoney
  return {
    animationDuration: 260,
    aria: {
      enabled: true,
      description: `${options.entityLabel || '商品'}${label}排行，共展示${selected.length}项。`,
    },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      confine: true,
      formatter: params => {
        const row = params[0]
        const source = selected[row?.dataIndex]
        const metadata = [source?.brand, source?.model].filter(Boolean).join(' / ')
        return [
          source?.name || '',
          metadata,
          `${row?.marker || ''}${label}：${valueFormatter(row?.value)}`,
        ].filter(Boolean).join('<br/>')
      },
    },
    grid: { top: 8, right: 26, bottom: 22, left: 10, containLabel: true },
    xAxis: {
      ...axisBase('value'),
      ...(metric === 'project_count' ? { minInterval: 1 } : {}),
      axisLabel: {
        color: '#64748b',
        fontSize: 11,
        formatter: axisFormatter,
      },
    },
    yAxis: {
      ...axisBase('category', selected.map(row => (
        options.linkable && row.detail_product_id
          ? { value: row.name, textStyle: { color: COLORS.blue, fontWeight: 600 } }
          : row.name
      ))),
      triggerEvent: Boolean(options.linkable),
      axisLabel: { color: '#475569', fontSize: 11, width: 108, overflow: 'truncate', formatter: value => shorten(value, 10) },
      splitLine: { show: false },
    },
    series: [{
      name: label,
      type: 'bar',
      barMaxWidth: 20,
      data: selected.map(row => ({
        value: row[metric],
        detail_product_id: row.detail_product_id || null,
        detail_product_type: row.detail_product_type || '',
        cursor: options.linkable && row.detail_product_id ? 'pointer' : 'default',
        ...(options.negativeTone && Number(row[metric] || 0) < 0
          ? { itemStyle: { color: COLORS.red, borderRadius: [4, 0, 0, 4] } }
          : {}),
      })),
      itemStyle: { color, borderRadius: [0, 4, 4, 0] },
    }],
  }
}

const productRankingChartHeight = computed(() => {
  const visibleCount = Math.min(Number(productRankLimit.value) || 10, statistics.value?.products?.length || 0)
  return `${Math.max(320, visibleCount * 24 + 80)}px`
})
const activeProductRankMeta = computed(() => {
  if (activeProductRank.value === 'quantity') {
    return { label: '销量', subtitle: '按方案商品总数量', color: COLORS.cyan }
  }
  if (activeProductRank.value === 'profit_amount') {
    return { label: '利润', subtitle: '已扣除A1成本及辅助费用', color: COLORS.green }
  }
  return { label: '销售额', subtitle: '业务员报价金额', color: COLORS.blue }
})
const productRankingOption = computed(() => rankingOption(
  statistics.value?.products,
  activeProductRank.value,
  activeProductRankMeta.value.color,
  activeProductRankMeta.value.label,
  {
    limit: productRankLimit.value,
    negativeTone: activeProductRank.value === 'profit_amount',
    linkable: true,
  },
))

function openProductDetail(productId, productType = 'product') {
  const id = Number(productId)
  if (!Number.isInteger(id) || id <= 0) return
  router.push({
    name: productType === 'temp' ? 'TempProductDetail' : 'ProductDetail',
    params: { id },
  })
}

function openRankedProduct(params, metric) {
  if (!['series', 'yAxis'].includes(params?.componentType)) return
  const rows = rankingRows(statistics.value?.products, metric, productRankLimit.value)
  const indexedRow = Number.isInteger(params?.dataIndex) ? rows[params.dataIndex] : null
  const row = indexedRow || rows.find(item => item.name === params?.value)
  openProductDetail(
    params?.data?.detail_product_id || row?.detail_product_id,
    params?.data?.detail_product_type || row?.detail_product_type,
  )
}

function businessMetricMeta(metric, salesColor) {
  const option = BUSINESS_RANK_OPTIONS.find(row => row.value === metric) || BUSINESS_RANK_OPTIONS[1]
  if (metric === 'project_count') return { ...option, color: COLORS.violet }
  if (metric === 'profit_amount') return { ...option, color: COLORS.green }
  return { ...option, color: salesColor }
}

function businessMetricLabel(metric) {
  return businessMetricMeta(metric, COLORS.blue).label
}

function categoryMetricLabel(metric) {
  return PRODUCT_RANK_OPTIONS.find(row => row.value === metric)?.label || PRODUCT_RANK_OPTIONS[1].label
}

function pieMetricSubtitle(metric, label) {
  return metric === 'profit_amount' ? '按利润绝对值构成' : `按${label}构成`
}

function businessRankingOption(rowsKey, metricRef, salesColor, entityLabel, limit = 10) {
  return computed(() => {
    const meta = businessMetricMeta(metricRef.value, salesColor)
    return rankingOption(
      statistics.value?.[rowsKey],
      metricRef.value,
      meta.color,
      meta.label,
      {
        limit,
        entityLabel,
        negativeTone: metricRef.value === 'profit_amount',
      },
    )
  })
}

function pieOption(rows, metric, label, entityLabel, limit = 10) {
  const selected = [...(rows || [])]
    .sort((left, right) => Number(right[metric] || 0) - Number(left[metric] || 0))
    .slice(0, Number(limit) || 10)
  const isProfit = metric === 'profit_amount'
  const valueFormatter = metric === 'project_count'
    ? formatInteger
    : metric === 'quantity' ? formatQuantity : formatMoney
  const data = selected
    .filter(row => Number(row[metric] || 0) !== 0)
    .map(row => {
      const rawValue = Number(row[metric] || 0)
      return {
        name: row.name,
        value: isProfit ? Math.abs(rawValue) : rawValue,
        rawValue,
      }
    })
  return {
    animationDuration: 260,
    aria: {
      enabled: true,
      description: `${entityLabel}${label}构成，共展示${data.length}项。`,
    },
    color: CHART_COLORS,
    tooltip: {
      trigger: 'item',
      confine: true,
      formatter: params => {
        const percentText = isProfit ? `绝对值占比 ${params.percent}%` : `${params.percent}%`
        return `${params.name}<br/>${params.marker}${label}：${valueFormatter(params.data?.rawValue)}（${percentText}）`
      },
    },
    legend: {
      type: 'scroll',
      orient: 'vertical',
      right: 2,
      top: 'middle',
      width: 116,
      itemWidth: 10,
      itemHeight: 10,
      textStyle: { color: '#475569', fontSize: 11 },
      formatter: value => shorten(value, 8),
    },
    series: [{
      name: label,
      type: 'pie',
      radius: ['42%', '68%'],
      center: ['37%', '50%'],
      minAngle: 3,
      avoidLabelOverlap: true,
      label: { show: false },
      emphasis: { label: { show: true, fontSize: 12, fontWeight: 600 } },
      data,
    }],
  }
}

const ownerRankingOption = businessRankingOption('owners', activeOwnerRank, COLORS.blue, '负责人')
const categoryOption = computed(() => pieOption(
  statistics.value?.categories,
  activeCategoryRank.value,
  categoryMetricLabel(activeCategoryRank.value),
  '分类',
  12,
))
const orderTypeOption = computed(() => pieOption(
  statistics.value?.order_types,
  activeOrderTypeRank.value,
  businessMetricLabel(activeOrderTypeRank.value),
  '订单类型',
))
const customerRankingOption = businessRankingOption('customers', activeCustomerRank, COLORS.amber, '客户')
const stageOption = businessRankingOption('stages', activeStageRank, COLORS.slate, '项目阶段')

function selectPeriod(period) {
  activePeriod.value = period
  filters.dateRange = periodRange(period)
}

function handleDateRangeChange() {
  activePeriod.value = 'custom'
}

function requestParams() {
  const range = Array.isArray(filters.dateRange) ? filters.dateRange : []
  return {
    start_date: range[0] || undefined,
    end_date: range[1] || undefined,
    owner_id: filters.ownerId || undefined,
    order_type: filters.orderType || undefined,
    stage: filters.stage || undefined,
  }
}

function statisticsCacheKey(params) {
  const user = authStore.user || {}
  const viewerId = user.id || user.auth_user_id || user.user_id || 'current'
  const filterKey = Object.entries(params)
    .filter(([, value]) => value !== undefined && value !== '')
    .map(([key, value]) => `${key}=${String(value)}`)
    .join('&')
  return `opportunity-statistics:${STATISTICS_CACHE_VERSION}:${viewerId}:${filterKey}`
}

async function loadStatistics({ silent = false, force = false } = {}) {
  const sequence = ++requestSequence
  const params = requestParams()
  const cacheKey = statisticsCacheKey(params)
  const cached = force ? null : readListCache(cacheKey, STATISTICS_CACHE_MAX_AGE)
  if (cached && typeof cached === 'object') {
    statistics.value = cached
    silent = true
  }
  if (!silent) loading.value = true
  errorMessage.value = ''
  try {
    const response = await api.get('/opportunities/statistics', {
      params: { ...params, ...(force ? { refresh: 1 } : {}) },
    })
    if (sequence !== requestSequence) return
    statistics.value = response.data
    writeListCache(cacheKey, response.data)
    if (response.data?.meta?.syncing && syncRetryCount < 2) {
      syncRetryCount += 1
      window.clearTimeout(syncTimer)
      syncTimer = window.setTimeout(() => loadStatistics({ silent: true }), 1800)
    } else {
      syncRetryCount = 0
    }
  } catch (error) {
    if (sequence !== requestSequence) return
    errorMessage.value = error?.response?.data?.message || error?.message || '统计数据加载失败'
  } finally {
    if (sequence === requestSequence) loading.value = false
  }
}

function scheduleLoad() {
  window.clearTimeout(loadTimer)
  loadTimer = window.setTimeout(() => {
    syncRetryCount = 0
    loadStatistics()
  }, 220)
}

watch(
  () => [
    ...(Array.isArray(filters.dateRange) ? filters.dateRange : []),
    filters.ownerId,
    filters.orderType,
    filters.stage,
  ],
  scheduleLoad,
)

onMounted(() => loadStatistics())
onBeforeUnmount(() => {
  requestSequence += 1
  window.clearTimeout(loadTimer)
  window.clearTimeout(syncTimer)
})
</script>

<template>
  <section class="project-statistics" aria-labelledby="project-statistics-title">
    <header class="statistics-header">
      <div class="statistics-heading">
        <span class="statistics-heading-icon" aria-hidden="true"><BarChart3 :size="19" /></span>
        <div>
          <h1 id="project-statistics-title">统计视图</h1>
          <p>方案经营数据</p>
        </div>
      </div>
      <div class="statistics-header-actions">
        <span v-if="meta.syncing" class="sync-status">数据同步中</span>
        <span v-else-if="meta.generated_at" class="generated-time">
          更新于 {{ new Date(meta.generated_at).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }) }}
        </span>
        <button
          type="button"
          class="icon-button"
          :disabled="loading"
          aria-label="刷新统计数据"
          title="刷新统计数据"
          @click="loadStatistics({ force: true })"
        >
          <RefreshCw :size="16" :class="{ spinning: loading }" />
        </button>
      </div>
    </header>

    <div class="statistics-filter" aria-label="统计筛选">
      <div class="period-switch" aria-label="日期快捷筛选">
        <button
          v-for="option in PERIOD_OPTIONS"
          :key="option.value"
          type="button"
          :class="{ active: activePeriod === option.value }"
          @click="selectPeriod(option.value)"
        >
          {{ option.label }}
        </button>
      </div>
      <el-date-picker
        v-model="filters.dateRange"
        type="daterange"
        value-format="YYYY-MM-DD"
        range-separator="至"
        start-placeholder="开始日期"
        end-placeholder="结束日期"
        unlink-panels
        class="date-range-filter"
        aria-label="按业务日期筛选"
        @change="handleDateRangeChange"
      />
      <el-select v-model="filters.ownerId" clearable filterable placeholder="全部负责人" class="statistics-select" aria-label="筛选负责人">
        <el-option v-for="owner in filterOptions.owners" :key="owner.id" :value="owner.id" :label="owner.name" />
      </el-select>
      <el-select v-model="filters.orderType" clearable placeholder="全部订单类型" class="statistics-select" aria-label="筛选订单类型">
        <el-option v-for="option in filterOptions.order_types" :key="option.value" :value="option.value" :label="option.label" />
      </el-select>
      <el-select v-model="filters.stage" clearable placeholder="全部项目阶段" class="statistics-select" aria-label="筛选项目阶段">
        <el-option v-for="option in filterOptions.stages" :key="option.value" :value="option.value" :label="option.label" />
      </el-select>
    </div>

    <div v-if="errorMessage && !statistics" class="statistics-error" role="alert">
      <span>{{ errorMessage }}</span>
      <button type="button" @click="loadStatistics()">重新加载</button>
    </div>

    <div v-loading="loading" class="statistics-content">
      <div class="metric-grid">
        <article v-for="card in summaryCards" :key="card.key" class="metric-card">
          <span class="metric-icon" :class="`tone-${card.tone}`" aria-hidden="true">
            <component :is="card.icon" :size="19" />
          </span>
          <div>
            <span class="metric-label">
              {{ card.label }}
              <el-tooltip :content="card.help" placement="top" :show-after="250">
                <CircleHelp :size="13" aria-label="查看计算公式" tabindex="0" />
              </el-tooltip>
            </span>
            <strong>{{ card.value }}</strong>
          </div>
        </article>
      </div>

      <section class="product-ranking-series" aria-labelledby="product-ranking-title">
        <header class="panel-heading product-ranking-heading">
          <div>
            <h2 id="product-ranking-title">商品{{ activeProductRankMeta.label }}排行</h2>
            <span>{{ activeProductRankMeta.subtitle }}</span>
          </div>
          <div class="product-ranking-controls">
            <div class="metric-switch compact" role="tablist" aria-label="商品排行指标">
              <button
                v-for="option in PRODUCT_RANK_OPTIONS"
                :key="option.value"
                type="button"
                role="tab"
                :aria-selected="activeProductRank === option.value"
                :class="{ active: activeProductRank === option.value }"
                @click="activeProductRank = option.value"
              >
                {{ option.label }}
              </button>
            </div>
            <label class="rank-limit-control">
              <span>展示范围</span>
              <el-select v-model="productRankLimit" aria-label="调整商品排行榜展示数量">
                <el-option
                  v-for="limit in PRODUCT_RANK_LIMIT_OPTIONS"
                  :key="limit"
                  :label="`前 ${limit} 名`"
                  :value="limit"
                />
              </el-select>
            </label>
          </div>
        </header>
        <section v-if="statistics?.products?.length" class="single-product-ranking">
          <v-chart
            :option="productRankingOption"
            class="single-product-ranking-chart"
            :style="{ height: productRankingChartHeight }"
            autoresize
            @click="params => openRankedProduct(params, activeProductRank)"
          />
        </section>
        <div v-else class="chart-empty">当前筛选范围暂无商品数据</div>
      </section>

      <section class="chart-panel chart-panel-wide">
        <header class="panel-heading">
          <div>
            <h2>经营趋势</h2>
            <span>历史导入按订单日期，普通方案按保存日期</span>
          </div>
          <div class="metric-switch" role="tablist" aria-label="趋势指标">
            <button
              v-for="option in TREND_OPTIONS"
              :key="option.value"
              type="button"
              role="tab"
              :aria-selected="activeTrend === option.value"
              :class="{ active: activeTrend === option.value }"
              @click="activeTrend = option.value"
            >
              {{ option.label }}
            </button>
          </div>
        </header>
        <v-chart v-if="statistics?.trend?.length" :option="trendOption" class="chart chart-trend" autoresize />
        <div v-else class="chart-empty">当前筛选范围暂无趋势数据</div>
      </section>

      <div class="chart-grid">
        <section class="chart-panel">
          <header class="panel-heading">
            <div><h2>负责人排行</h2><span>按{{ businessMetricLabel(activeOwnerRank) }}</span></div>
            <div class="metric-switch compact" role="tablist" aria-label="负责人排行指标">
              <button
                v-for="option in BUSINESS_RANK_OPTIONS"
                :key="option.value"
                type="button"
                role="tab"
                :aria-selected="activeOwnerRank === option.value"
                :class="{ active: activeOwnerRank === option.value }"
                @click="activeOwnerRank = option.value"
              >
                {{ option.label }}
              </button>
            </div>
          </header>
          <v-chart v-if="statistics?.owners?.length" :option="ownerRankingOption" class="chart" autoresize />
          <div v-else class="chart-empty">暂无负责人数据</div>
        </section>

        <section class="chart-panel">
          <header class="panel-heading">
            <div>
              <h2>分类排行</h2>
              <span>{{ pieMetricSubtitle(activeCategoryRank, categoryMetricLabel(activeCategoryRank)) }}</span>
            </div>
            <div class="metric-switch compact" role="tablist" aria-label="分类排行指标">
              <button
                v-for="option in PRODUCT_RANK_OPTIONS"
                :key="option.value"
                type="button"
                role="tab"
                :aria-selected="activeCategoryRank === option.value"
                :class="{ active: activeCategoryRank === option.value }"
                @click="activeCategoryRank = option.value"
              >
                {{ option.label }}
              </button>
            </div>
          </header>
          <v-chart v-if="statistics?.categories?.length" :option="categoryOption" class="chart" autoresize />
          <div v-else class="chart-empty">暂无分类数据</div>
        </section>

        <section class="chart-panel">
          <header class="panel-heading">
            <div>
              <h2>订单类型构成</h2>
              <span>{{ pieMetricSubtitle(activeOrderTypeRank, businessMetricLabel(activeOrderTypeRank)) }}</span>
            </div>
            <div class="metric-switch compact" role="tablist" aria-label="订单类型指标">
              <button
                v-for="option in BUSINESS_RANK_OPTIONS"
                :key="option.value"
                type="button"
                role="tab"
                :aria-selected="activeOrderTypeRank === option.value"
                :class="{ active: activeOrderTypeRank === option.value }"
                @click="activeOrderTypeRank = option.value"
              >
                {{ option.label }}
              </button>
            </div>
          </header>
          <v-chart v-if="statistics?.order_types?.length" :option="orderTypeOption" class="chart" autoresize />
          <div v-else class="chart-empty">暂无订单类型数据</div>
        </section>

        <section class="chart-panel">
          <header class="panel-heading">
            <div><h2>客户排行</h2><span>按{{ businessMetricLabel(activeCustomerRank) }}</span></div>
            <div class="metric-switch compact" role="tablist" aria-label="客户排行指标">
              <button
                v-for="option in BUSINESS_RANK_OPTIONS"
                :key="option.value"
                type="button"
                role="tab"
                :aria-selected="activeCustomerRank === option.value"
                :class="{ active: activeCustomerRank === option.value }"
                @click="activeCustomerRank = option.value"
              >
                {{ option.label }}
              </button>
            </div>
          </header>
          <v-chart v-if="statistics?.customers?.length" :option="customerRankingOption" class="chart" autoresize />
          <div v-else class="chart-empty">暂无客户数据</div>
        </section>

        <section class="chart-panel">
          <header class="panel-heading">
            <div><h2>项目阶段分布</h2><span>按{{ businessMetricLabel(activeStageRank) }}</span></div>
            <div class="metric-switch compact" role="tablist" aria-label="项目阶段指标">
              <button
                v-for="option in BUSINESS_RANK_OPTIONS"
                :key="option.value"
                type="button"
                role="tab"
                :aria-selected="activeStageRank === option.value"
                :class="{ active: activeStageRank === option.value }"
                @click="activeStageRank = option.value"
              >
                {{ option.label }}
              </button>
            </div>
          </header>
          <v-chart v-if="statistics?.stages?.length" :option="stageOption" class="chart" autoresize />
          <div v-else class="chart-empty">暂无项目阶段数据</div>
        </section>
      </div>

    </div>
  </section>
</template>

<style scoped>
.project-statistics {
  --statistics-border: #e2e8f0;
  --statistics-muted: #64748b;
  --statistics-surface: #ffffff;
  min-width: 0;
  min-height: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 12px;
  overflow-y: auto;
  scrollbar-gutter: stable;
  padding-right: 4px;
  padding-bottom: 12px;
  scrollbar-width: thin;
  scrollbar-color: #94a3b8 transparent;
}

.project-statistics::-webkit-scrollbar { width: 7px; }
.project-statistics::-webkit-scrollbar-track { background: transparent; }
.project-statistics::-webkit-scrollbar-thumb { border-radius: 6px; background: #94a3b8; }
.project-statistics::-webkit-scrollbar-thumb:hover { background: #64748b; }

.project-statistics > .statistics-header,
.project-statistics > .statistics-filter,
.project-statistics > .statistics-error,
.project-statistics > .statistics-content {
  flex: 0 0 auto;
}

.statistics-header,
.statistics-filter,
.chart-panel,
.product-ranking-series {
  border: 1px solid var(--statistics-border);
  border-radius: 8px;
  background: var(--statistics-surface);
}

.statistics-header {
  min-height: 68px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 12px 16px;
}

.statistics-heading,
.statistics-header-actions,
.panel-heading,
.panel-heading > div,
.metric-switch,
.period-switch {
  display: flex;
  align-items: center;
}

.statistics-heading { min-width: 0; gap: 11px; }
.statistics-heading-icon {
  width: 40px;
  height: 40px;
  flex: 0 0 40px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  color: #2563eb;
  background: #eff6ff;
}
.statistics-heading h1 { margin: 0; color: #0f172a; font-size: 18px; font-weight: 700; line-height: 1.3; }
.statistics-heading p { margin: 3px 0 0; color: var(--statistics-muted); font-size: 12px; }
.statistics-header-actions { flex: 0 0 auto; gap: 9px; color: var(--statistics-muted); font-size: 12px; }
.sync-status { color: #b45309; }
.icon-button {
  width: 34px;
  height: 34px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  color: #475569;
  background: #fff;
}
.icon-button:hover:not(:disabled) { border-color: #93c5fd; color: #1d4ed8; background: #eff6ff; }
.icon-button:disabled { cursor: not-allowed; opacity: .55; }
.spinning { animation: spin .8s linear infinite; }

.statistics-filter {
  min-height: 56px;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 10px 12px;
}

.period-switch,
.metric-switch {
  flex: 0 0 auto;
  gap: 2px;
  border: 1px solid #dbe4ef;
  border-radius: 7px;
  padding: 2px;
  background: #f8fafc;
}
.period-switch button,
.metric-switch button {
  min-height: 28px;
  border: 0;
  border-radius: 5px;
  padding: 0 9px;
  color: #64748b;
  background: transparent;
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}
.period-switch button:hover,
.metric-switch button:hover { color: #1d4ed8; background: #fff; }
.period-switch button.active,
.metric-switch button.active { color: #fff; background: #334155; }
.metric-switch.compact button { min-height: 26px; padding: 0 8px; }
.date-range-filter { width: 248px; flex: 0 0 248px; }
.statistics-select { width: 150px; flex: 0 0 150px; }
.statistics-content { width: 100%; min-height: 320px; display: flex; flex-direction: column; gap: 12px; }
.statistics-error {
  min-height: 46px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  border: 1px solid #fecaca;
  border-radius: 8px;
  color: #b91c1c;
  background: #fef2f2;
  font-size: 13px;
}
.statistics-error button { border: 0; color: #b91c1c; background: transparent; font-weight: 700; }

.metric-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 10px;
}
.metric-card {
  min-width: 0;
  min-height: 86px;
  display: flex;
  align-items: center;
  gap: 10px;
  border: 1px solid var(--statistics-border);
  border-radius: 8px;
  padding: 12px;
  background: #fff;
}
.metric-icon {
  width: 36px;
  height: 36px;
  flex: 0 0 36px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 7px;
}
.metric-card > div { min-width: 0; }
.metric-card span:not(.metric-icon) { display: block; color: var(--statistics-muted); font-size: 12px; }
.metric-card span.metric-label { display: inline-flex; align-items: center; gap: 4px; }
.metric-label svg { flex: 0 0 auto; color: #94a3b8; cursor: help; }
.metric-card strong {
  display: block;
  margin-top: 5px;
  overflow: hidden;
  color: #0f172a;
  font-size: 18px;
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.tone-blue { color: #1d4ed8; background: #eff6ff; }
.tone-green { color: #047857; background: #ecfdf5; }
.tone-amber { color: #b45309; background: #fffbeb; }
.tone-cyan { color: #0e7490; background: #ecfeff; }
.tone-violet { color: #6d28d9; background: #f5f3ff; }
.tone-red { color: #b91c1c; background: #fef2f2; }

.product-ranking-series { min-width: 0; overflow: hidden; }
.product-ranking-heading { min-height: 58px; }
.product-ranking-controls { display: flex; align-items: center; gap: 10px; }
.rank-limit-control { display: inline-flex; align-items: center; gap: 8px; color: #64748b; font-size: 12px; white-space: nowrap; }
.rank-limit-control :deep(.el-select) { width: 108px; }
.single-product-ranking { min-width: 0; padding: 0 12px 8px; }
.single-product-ranking-chart { width: 100%; min-height: 320px; }

.chart-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.chart-panel { min-width: 0; overflow: hidden; }
.panel-heading {
  min-height: 50px;
  justify-content: space-between;
  gap: 10px;
  border-bottom: 1px solid #edf2f7;
  padding: 9px 12px;
}
.panel-heading > div:first-child { min-width: 0; flex-direction: column; align-items: flex-start; gap: 2px; }
.panel-heading h2 { margin: 0; color: #0f172a; font-size: 14px; font-weight: 700; }
.panel-heading span { color: var(--statistics-muted); font-size: 11px; }
.chart { width: 100%; height: 300px; }
.chart-trend { height: 320px; }
.chart-empty {
  height: 300px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #94a3b8;
  font-size: 13px;
}

@keyframes spin { to { transform: rotate(360deg); } }

@media (max-width: 1360px) {
  .metric-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}

@media (max-width: 980px) {
  .chart-grid { grid-template-columns: minmax(0, 1fr); }
  .statistics-header { align-items: flex-start; }
  .generated-time { display: none; }
}

@media (max-width: 720px) {
  .statistics-header { align-items: center; }
  .statistics-heading p { display: none; }
  .metric-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .metric-card { min-height: 80px; padding: 10px; }
  .metric-card strong { font-size: 16px; }
  .panel-heading { align-items: flex-start; flex-direction: column; }
  .product-ranking-controls { align-items: flex-start; flex-direction: column; }
  .chart { height: 280px; }
}
</style>
