<script setup lang="ts">
import PersonnelPicker from './PersonnelPicker.vue'
import { peopleForRecordNames } from './personnel-directory'
import { computed, onMounted, ref, useId, watch } from 'vue'
import { ArrowDown, ArrowUp, ChevronDown, ChevronLeft, ChevronRight, RefreshCw, Search, SlidersHorizontal } from '@lucide/vue'
import { listApprovalRecords } from './api'
import type { ApprovalRecord, ApprovalRecordScope, AuthUser } from './types'
import { categoryLabel } from './workflow-categories'
import './approval-status.css'

const props = defineProps<{ scope: ApprovalRecordScope; directory: AuthUser[] }>()
const emit = defineEmits<{ detail: [id: string]; handle: [id: string] }>()
const records = ref<ApprovalRecord[]>([])
const loading = ref(false)
const error = ref('')
const scope = computed(() => props.scope)
const emptyFilters = { title: '', summary: '', applicant: '', createdDate: '', node: '', arrivalDate: '', stage: '' }
const filters = ref({ ...emptyFilters })
const exactApplicant = ref(false)
const applicantPeople = computed(() => peopleForRecordNames(records.value.filter(record => inScope(record, scope.value)).map(record => record.applicant), props.directory))
const hasFilters = computed(() => Object.values(filters.value).some(Boolean))
const moreFilters = ref(false)
const moreFiltersId = useId()
const additionalFilterCount = computed(() => [filters.value.summary, filters.value.node, filters.value.createdDate, filters.value.arrivalDate].filter(Boolean).length)
const sortBy = ref<'createdAt' | 'taskArrivedAt'>(props.scope === 'pending' ? 'taskArrivedAt' : 'createdAt')
const timeLabel = computed(() => sortBy.value === 'taskArrivedAt' ? '任务到达时间' : '发起时间')
const descending = ref(true)
const page = ref(1)
const pageSize = 20
const scopes = [
  { key: 'pending', label: '待我处理' },
  { key: 'mine', label: '我创建的' },
  { key: 'processed', label: '我已处理' },
  { key: 'copied', label: '抄送我的' },
] as const
const activeScope = computed(() => scopes.find(item => item.key === scope.value) ?? scopes[0])
const stages = [
  { key: 'approving', label: '待审批' }, { key: 'executing', label: '执行中' },
  { key: 'pending_assignment', label: '待分配' }, { key: 'returned', label: '已退回' },
  { key: 'completed', label: '已完成' }, { key: 'rejected', label: '已拒绝' }, { key: 'recalled', label: '已撤回' },
]
function inScope(record: ApprovalRecord, key: ApprovalRecordScope) {
  if (key === 'mine') return record.mine
  if (key === 'pending') return record.canHandle
  if (key === 'processed') return record.processed
  return record.copied === true
}
const contains = (value: string, query: string) => value.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase())
const filtered = computed(() => records.value.filter(record =>
  inScope(record, scope.value) &&
  contains(record.title, filters.value.title) &&
  contains([record.workflowName, categoryLabel(record.category), ...record.currentHandlers].join(' '), filters.value.summary) &&
  (!filters.value.applicant || (exactApplicant.value ? record.applicant === filters.value.applicant : contains(record.applicant, filters.value.applicant))) &&
  contains(record.currentNode, filters.value.node) &&
  (!filters.value.createdDate || localDate(record.createdAt) === filters.value.createdDate) &&
  (!filters.value.arrivalDate || localDate(record.taskArrivedAt) === filters.value.arrivalDate) &&
  (!filters.value.stage || record.stage === filters.value.stage)).sort((left, right) => {
    const leftTime = left[sortBy.value]
    const rightTime = right[sortBy.value]
    if (!leftTime || !rightTime) return Number(Boolean(rightTime)) - Number(Boolean(leftTime))
    return (Date.parse(leftTime) - Date.parse(rightTime)) * (descending.value ? -1 : 1)
  }))
const pageCount = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize)))
const rows = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
const stageName = (key: string) => stages.find(item => item.key === key)?.label ?? key
function localDate(value?: string | null) {
  if (!value) return ''
  const date = new Date(value)
  return Number.isFinite(date.getTime()) ? [date.getFullYear(), String(date.getMonth() + 1).padStart(2, '0'), String(date.getDate()).padStart(2, '0')].join('-') : ''
}
function displayDate(value?: string | null) { return value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '—' }
function compactDate(value?: string | null) {
  if (!value || !localDate(value)) return '—'
  return `${localDate(value)} ${new Date(value).toLocaleTimeString('zh-CN', { hour12: false, hour: '2-digit', minute: '2-digit' })}`
}
function sort(column: 'createdAt' | 'taskArrivedAt') {
  descending.value = sortBy.value === column ? !descending.value : true
  sortBy.value = column
}
function sortState(column: 'createdAt' | 'taskArrivedAt') {
  return sortBy.value === column ? descending.value ? 'descending' : 'ascending' : 'none'
}
async function refresh() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    records.value = await listApprovalRecords('personal')
  } catch {
    error.value = '审批记录加载失败'
  } finally { loading.value = false }
}
function showError(message: string) { error.value = message }
watch(scope, value => { sortBy.value = value === 'pending' ? 'taskArrivedAt' : 'createdAt'; descending.value = true })
watch([scope, filters, sortBy, descending], () => { page.value = 1 }, { deep: true })
watch(pageCount, count => { if (page.value > count) page.value = count })
function resetFilters() { filters.value = { ...emptyFilters }; exactApplicant.value = false }

let drag: { x: number; scroll: number; pointerId: number; moved: boolean } | null = null
function startPan(event: PointerEvent) {
  const element = event.currentTarget as HTMLElement
  element.dataset.dragged = 'false'
  if (event.pointerType !== 'mouse' || event.button !== 0 || (event.target as HTMLElement).closest('button,a,input,select,textarea,[contenteditable]')) return
  if (element.scrollWidth <= element.clientWidth) return
  drag = { x: event.clientX, scroll: element.scrollLeft, pointerId: event.pointerId, moved: false }
}
function movePan(event: PointerEvent) {
  if (!drag || event.pointerId !== drag.pointerId || Math.abs(event.clientX - drag.x) < 5) return
  const element = event.currentTarget as HTMLElement
  drag.moved = true
  element.dataset.dragged = 'true'
  element.setPointerCapture(event.pointerId)
  element.scrollLeft = drag.scroll - (event.clientX - drag.x)
  event.preventDefault()
}
function endPan(event: PointerEvent) {
  const element = event.currentTarget as HTMLElement
  if (element.hasPointerCapture(event.pointerId)) element.releasePointerCapture(event.pointerId)
  drag = null
}
function preventPanClick(event: MouseEvent) {
  const element = event.currentTarget as HTMLElement
  if (element.dataset.dragged === 'true' && event.detail) { event.preventDefault(); event.stopPropagation(); element.dataset.dragged = 'false' }
}
function panWithKeys(event: KeyboardEvent) {
  if (event.target !== event.currentTarget || !['ArrowLeft', 'ArrowRight'].includes(event.key)) return
  event.preventDefault()
  ;(event.currentTarget as HTMLElement).scrollLeft += event.key === 'ArrowRight' ? 120 : -120
}

onMounted(() => { void refresh() })
defineExpose({ refresh, showError })
</script>

<template>
  <main class="approval-status-page">
    <section class="approval-status-table-panel" aria-label="审批流程记录" :aria-busy="loading">
      <header class="approval-status-heading">
        <h1>{{ activeScope.label }}</h1>
        <button type="button" class="status-tool" :disabled="loading" @click="refresh"><RefreshCw :size="14" aria-hidden="true" />{{ loading ? '刷新中…' : '刷新' }}</button>
      </header>
      <div v-if="error" class="approval-status-error" role="alert">{{ error }} <button type="button" class="status-tool" @click="refresh">重试</button></div>
      <div class="approval-status-toolbar" role="search" aria-label="筛选审批记录">
        <div class="status-title-search"><Search :size="16" aria-hidden="true" /><input v-model="filters.title" type="search" aria-label="筛选标题" placeholder="搜索申请标题" /></div>
        <div class="status-applicant-filter"><PersonnelPicker v-model="filters.applicant" :users="applicantPeople" label="筛选发起人" placeholder="发起人：搜索或按部门选择" @update:model-value="exactApplicant = true"><input v-model="filters.applicant" type="search" aria-label="筛选发起人" placeholder="搜索发起人" @input="exactApplicant = false" /></PersonnelPicker></div>
        <select v-model="filters.stage" aria-label="筛选状态"><option value="">全部状态</option><option v-for="item in stages" :key="item.key" :value="item.key">{{ item.label }}</option></select>
        <button type="button" class="status-filter-toggle" :class="{ active: moreFilters || additionalFilterCount }" :aria-expanded="moreFilters" :aria-controls="moreFiltersId" @click="moreFilters = !moreFilters"><SlidersHorizontal :size="14" aria-hidden="true" />更多筛选<span v-if="additionalFilterCount" class="status-filter-count">{{ additionalFilterCount }}</span><ChevronDown :size="14" aria-hidden="true" /></button>
        <button type="button" class="status-tool status-reset" :disabled="!hasFilters" @click="resetFilters">清空筛选</button>
      </div>
      <div v-show="moreFilters" :id="moreFiltersId" class="approval-status-more-filters" role="group" aria-label="更多筛选条件">
        <label>审批流程<input v-model="filters.summary" type="search" aria-label="筛选审批流程" placeholder="流程、分类或处理人" /></label>
        <label>当前节点<input v-model="filters.node" type="search" aria-label="筛选当前节点" placeholder="搜索节点名称" /></label>
        <label>发起日期<input v-model="filters.createdDate" type="date" aria-label="筛选发起日期" /></label>
        <label>任务到达日期<input v-model="filters.arrivalDate" type="date" aria-label="筛选任务到达日期" /></label>
        <label>时间排序<div class="status-time-order"><select v-model="sortBy" aria-label="时间排序字段"><option value="createdAt">发起时间</option><option value="taskArrivedAt">任务到达时间</option></select><button type="button" class="status-tool" :aria-label="descending ? '切换为时间升序' : '切换为时间降序'" @click="descending = !descending"><component :is="descending ? ArrowDown : ArrowUp" :size="14" aria-hidden="true" />{{ descending ? '最新优先' : '最早优先' }}</button></div></label>
      </div>
      <div class="approval-status-table-scroll" tabindex="0" role="region" aria-label="审批记录表格"
        @pointerdown="startPan" @pointermove="movePan" @pointerup="endPan" @pointercancel="endPan" @pointerleave="event => { if (drag && !drag.moved) endPan(event) }" @click.capture="preventPanClick" @keydown="panWithKeys">
        <table class="approval-status-table" aria-label="审批记录">
          <colgroup><col class="status-col-title" /><col class="status-col-workflow" /><col class="status-col-applicant" /><col class="status-col-node" /><col class="status-col-time" /><col class="status-col-stage" /><col class="status-col-action" /></colgroup>
          <thead>
            <tr>
              <th scope="col">申请标题</th><th scope="col">审批流程</th><th scope="col">发起人</th><th scope="col">当前节点</th>
              <th scope="col" :aria-sort="sortState(sortBy)"><button type="button" class="status-sort" @click="sort(sortBy)">{{ timeLabel }} <component :is="descending ? ArrowDown : ArrowUp" :size="13" aria-hidden="true" /></button></th>
              <th scope="col">状态</th><th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="record in rows" :key="record.id" :data-record-id="record.id">
              <td><button type="button" class="status-record-title" @click="emit('detail', record.id)">{{ record.title }}</button></td>
              <td><span class="status-record-workflow" :title="record.workflowName">{{ record.workflowName }}</span><small>{{ categoryLabel(record.category) }}</small></td>
              <td>{{ record.applicant }}</td>
              <td><span>{{ record.currentNode || '—' }}</span><small v-if="record.currentHandlers.length" :title="record.currentHandlers.join('、')">{{ record.currentHandlers.join('、') }}</small></td>
              <td class="status-record-time"><time :datetime="record[sortBy] || undefined" :title="displayDate(record[sortBy])">{{ compactDate(record[sortBy]) }}</time></td>
              <td><span :class="['status-stage-badge', record.stage]">{{ stageName(record.stage) }}</span></td>
              <td><div class="status-row-actions"><button v-if="record.canHandle" type="button" @click="emit('handle', record.id)">去处理</button><button v-else type="button" @click="emit('detail', record.id)">查看</button></div></td>
            </tr>
            <tr v-if="!rows.length"><td colspan="7" class="approval-status-empty">{{ loading ? '正在加载审批记录…' : error ? '记录暂时无法显示，请重试' : hasFilters ? '没有符合筛选条件的记录' : '暂无审批记录' }}</td></tr>
          </tbody>
        </table>
      </div>
      <div class="approval-status-mobile-list" role="list" aria-label="审批记录列表">
        <article v-for="record in rows" :key="record.id" role="listitem" class="status-mobile-record" :data-record-id="record.id">
          <div class="status-mobile-record-heading"><button type="button" class="status-record-title" @click="emit('detail', record.id)">{{ record.title }}</button><span :class="['status-stage-badge', record.stage]">{{ stageName(record.stage) }}</span></div>
          <p class="status-mobile-workflow">{{ record.workflowName }} · {{ categoryLabel(record.category) }}</p>
          <dl><div><dt>发起人</dt><dd>{{ record.applicant }}</dd></div><div><dt>当前节点</dt><dd>{{ record.currentNode || '—' }}<span v-if="record.currentHandlers.length"> · {{ record.currentHandlers.join('、') }}</span></dd></div></dl>
          <footer><span>{{ timeLabel }}<time :datetime="record[sortBy] || undefined">{{ compactDate(record[sortBy]) }}</time></span><button type="button" class="status-tool" @click="record.canHandle ? emit('handle', record.id) : emit('detail', record.id)">{{ record.canHandle ? '去处理' : '查看详情' }}<ChevronRight :size="14" aria-hidden="true" /></button></footer>
        </article>
        <p v-if="!rows.length" class="approval-status-empty" role="status">{{ loading ? '正在加载审批记录…' : error ? '记录暂时无法显示，请重试' : hasFilters ? '没有符合筛选条件的记录' : '暂无审批记录' }}</p>
      </div>
      <footer v-if="filtered.length" class="approval-status-pagination"><span role="status">共 {{ filtered.length }} 条 · 每页 {{ pageSize }} 条</span><div><button type="button" aria-label="上一页" :disabled="page <= 1" @click="page--"><ChevronLeft :size="14" aria-hidden="true" />上一页</button><span aria-label="当前页">{{ page }} / {{ pageCount }}</span><button type="button" aria-label="下一页" :disabled="page >= pageCount" @click="page++">下一页<ChevronRight :size="14" aria-hidden="true" /></button></div></footer>
    </section>
  </main>
</template>
