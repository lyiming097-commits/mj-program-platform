<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { PlatformTableFilterMenu } from '@platform-ui'
import ProjectProductStageFilter from '../components/ProjectProductStageFilter.vue'
import { RefreshCw, RotateCcw, SlidersHorizontal, Info, ChevronDown, ChevronRight, ArrowLeft } from 'lucide-vue-next'
import { apiGet, apiPatch } from '../api'
import ProjectProductDataRow from '../components/ProjectProductDataRow.vue'
import { useAuthStore } from '../stores/auth'

const authStore = useAuthStore()

const emit = defineEmits(['dirty-change', 'busy-change', 'request-leave'])
defineProps({ suspended: Boolean })
const route = useRoute(), router = useRouter()
const data = ref(null), loading = ref(false), error = ref(''), notice = ref('')
const tableScroll = ref(null), expanded = ref(new Set()), projectSearch = ref({}), sourceRows = ref({})
const priceKeys = ['quote_unit_price', 'a1_unit_price', 'a0_unit_price', 'bom_unit_price']
const draft = reactive({ q: '', projects: [], solutions: [], stages: [], owner: '', status: '', missing: '', ...Object.fromEntries(priceKeys.map(key => [key, ''])) })
const tabs = [{ value: 'details', label: '项目产品明细' }, { value: 'products', label: '按产品汇总' }]
const stageColumnWidth = 120
const view = computed(() => route.query.view === 'products' ? 'products' : 'details')
const page = computed(() => Math.max(1, Number.parseInt(route.query.page, 10) || 1))
const pageCount = computed(() => Math.max(1, Math.ceil((data.value?.total || 0) / 25)))
const options = computed(() => data.value?.options || {})
const legacyStageOptions = ref([])
const stageOptions = computed(() => options.value.stages || legacyStageOptions.value)
const solutionOptions = computed(() => (options.value.solutions || []).filter(item => !draft.projects.length || draft.projects.includes(item.project_id)))
const priceFields = computed(() => data.value?.price_fields || [{ key: 'unit_price', label: '报价单价' }])
const editingSupported = computed(() => data.value?.row_editing === true)
const priceOptions = [{ value: 'missing', label: '未填写' }, { value: 'zero', label: '为 0' }, { value: 'filled', label: '已填写' }]
const money = value => Number(value || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const quantity = value => Number(value || 0).toLocaleString('zh-CN', { maximumFractionDigits: 3 })
const sourceLabels = { product: '正式产品', temp: '临时产品', unmatched: '未匹配' }
const hasFilters = computed(() => Boolean(draft.q || draft.projects.length || draft.solutions.length || draft.stages.length || draft.owner || draft.status || draft.missing || priceKeys.some(key => draft[key]) || route.query.product_key))
const extraFilterCount = computed(() => Number(Boolean(draft.owner)) + Number(Boolean(draft.status)) + Number(Boolean(draft.solutions.length)) + Number(Boolean(draft.stages.length)))
const extraFiltersOpen = ref(false)
const visiblePages = computed(() => {
  if (pageCount.value <= 7) return Array.from({ length: pageCount.value }, (_, index) => index + 1)
  const candidates = [...new Set([1, pageCount.value, page.value - 1, page.value, page.value + 1])].filter(value => value >= 1 && value <= pageCount.value).sort((a, b) => a - b)
  return candidates.flatMap((value, index) => index && value - candidates[index - 1] > 1 ? [`ellipsis-${value}`, value] : [value])
})
const detailColumns = computed(() => [
  ['index', '序号', 48], ['stage', '阶段', stageColumnWidth], ['project', '项目 / 客户', 180], ['kingdee_code', '金蝶代码', 140],
  ['product', '产品', 160], ['model', '型号 / 配置', 140],
  ...priceFields.value.map(field => [field.key, field.label, 120]),
  ['unit', '单位', 60], ['item_quantity', '单间数量', 100], ['classroom_count', '间数', 60], ['quantity', '总数量', 90], ['amount', '报价金额', 120],
  ['owner', '负责人', 110], ['status', '项目状态', 100], ['solution', '方案 / 版本', 180], ['classroom', '教室', 110], ['remark', '备注', 200], ['actions', '操作', 128],
])
const productColumns = computed(() => [
  ['index', '序号', 48], ['product', '产品', 160], ['model', '型号 / 配置', 120], ['project', '关联项目', 260],
  ...priceFields.value.map(field => [field.key, field.label, 120]),
  ['unit', '单位', 56], ['project_count', '项目数', 72], ['quantity', '总数量', 85], ['amount', '报价合计', 120], ['source', '操作', 110],
])
const columns = computed(() => view.value === 'details' ? detailColumns.value : productColumns.value)
const numericColumns = new Set(['item_quantity', 'classroom_count', 'quantity', 'unit_price', 'amount', 'project_count', ...priceKeys])
const editingRow = ref(null), editDraft = reactive({}), editInitial = ref({}), editError = ref(''), fieldErrors = ref({}), editConflict = ref(false)
const saving = ref(false), editingLoadingId = ref(null)
const lookingUp = ref(false), priceLookupToken = ref(null)
const busy = computed(() => saving.value || lookingUp.value || editingLoadingId.value !== null)
const normalized = (key, value) => key === 'remark' ? String(value ?? '') : String(value ?? '').trim() === '' ? null : String(value).trim()
const changes = computed(() => Object.fromEntries(Object.keys(editInitial.value).filter(key => {
  const value = normalized(key, editDraft[key]), original = normalized(key, editInitial.value[key])
  if (value === null || original === null || key === 'remark') return value !== original
  return !Number.isFinite(Number(value)) || Number(value) !== Number(original)
}).map(key => [key, normalized(key, editDraft[key])])))
const dirty = computed(() => Boolean(editingRow.value && Object.keys(changes.value).length))
watch(dirty, value => emit('dirty-change', value), { flush: 'sync' })
watch(busy, value => emit('busy-change', value), { flush: 'sync' })
let sequence = 0, searchTimer, editSequence = 0
let stageLookup = null
const sourceTimers = new Map()

async function projectStages() {
  // The unified preview uses the existing production API until backend release.
  // Read one permission-scoped summary for the list, never one CRM request per row.
  if (!stageLookup) stageLookup = Promise.all([
    apiGet('/api/maijie-mall/opportunities', { view: 'summary' }, { timeoutMs: 90000 }),
    apiGet('/api/maijie-mall/opportunities/stages'),
  ]).then(([projects, stages]) => {
    if (!Array.isArray(projects.data?.items) || !Array.isArray(stages.data)) throw new Error('项目阶段读取失败，请刷新重试')
    const labels = { contract_review: '项目待审', project_review: '项目待审', project_signed: '项目签订',
      ...Object.fromEntries(stages.data.map(stage => [stage.value, stage.label])) }
    return new Map(projects.data.items.map(project => {
      const stage = String(project.stage || '').trim()
      return [String(project.id), { stage, stage_label: labels[stage] || stage || '未设置' }]
    }))
  })
  const pending = stageLookup
  let lookup
  try { lookup = await pending }
  catch (reason) {
    if (stageLookup === pending) stageLookup = null
    throw new Error(`项目阶段读取失败：${reason?.message || '请刷新重试'}`)
  }
  return lookup
}
async function withProjectStages(rows) {
  if (rows.every(row => typeof row.stage_label === 'string')) return rows
  const lookup = await projectStages()
  return rows.map(row => typeof row.stage_label === 'string' ? row : {
    ...row, ...(lookup.get(String(row.project_id)) || { stage: '', stage_label: '暂无项目信息' }),
  })
}

function discard() {
  priceLookupToken.value = null
  editingRow.value = null; editInitial.value = {}; editError.value = ''; fieldErrors.value = {}; editConflict.value = false
  for (const key of Object.keys(editDraft)) delete editDraft[key]
}
defineExpose({ discard })
function requestAction(action) {
  if (busy.value) return
  if (dirty.value) emit('request-leave', action)
  else { discard(); action() }
}
function navigate(values) {
  window.clearTimeout(searchTimer)
  const query = { ...route.query, page: undefined, ...values }
  for (const key of Object.keys(query)) if (!query[key]) delete query[key]
  return router.push({ path: '/project-products', query })
}
function search() { navigate({ ...draft, q: draft.q.trim(), projects: draft.projects.join(','), solutions: draft.solutions.join(','), stages: draft.stages.join(',') }) }
function scheduleSearch(event) { window.clearTimeout(searchTimer); if (!event.isComposing) searchTimer = window.setTimeout(search, 260) }
function changeProjects() { draft.solutions = []; search() }
function reset() { window.clearTimeout(searchTimer); router.push({ path: '/project-products', query: { view: view.value } }) }
function changeTab(value) {
  const restore = route.query.product_key && value === 'products' ? {
    projects: route.query.from_projects === 'all' ? undefined : route.query.from_projects, page: route.query.from_page || undefined,
  } : {}
  navigate({ view: value, product_key: undefined, product_name: undefined, from_projects: undefined, from_page: undefined, ...restore })
}
function tabKey(event, index) {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return
  event.preventDefault()
  const next = event.key === 'Home' ? 0 : event.key === 'End' ? 1 : 1 - index
  document.getElementById(`project-products-tab-${tabs[next].value}`)?.focus()
  changeTab(tabs[next].value)
}
function drilldown(row, project) {
  navigate({ view: 'details', product_key: row.key, product_name: row.name,
    from_projects: route.query.projects || 'all', from_page: String(page.value), projects: project ? String(project.id) : route.query.projects })
}
function openSource(row) { router.push({ path: `/opportunity/${row.project_id}/solution/${row.solution_id}`, query: { ...route.query } }) }
function params(extra = {}) {
  return { view: view.value, page: page.value, page_size: 25,
    ...Object.fromEntries(['q', 'projects', 'solutions', 'stages', 'owner', 'status', 'product_key', 'missing', ...priceKeys].map(key => [key, route.query[key] || ''])), ...extra }
}
async function legacyStageFilter() {
  const lookup = await projectStages()
  const labels = [...new Set([...lookup.values()].map(project => project.stage_label))].sort()
  const stages = String(route.query.stages || '').split(',').filter(Boolean)
  const projects = String(route.query.projects || '').split(',').filter(Boolean)
  const ids = [...lookup].filter(([id, project]) => stages.includes(project.stage_label) && (!projects.length || projects.includes(id))).map(([id]) => id)
  if (stages.length && ids.length > 500) throw new Error('当前服务暂不支持筛选超过 500 个项目的阶段，请缩小项目范围或等待阶段筛选接口发布')
  return { options: labels.map(label => ({ value: label, label })), ids, active: Boolean(stages.length) }
}
async function fetchProducts(values, fallback = null) {
  const empty = fallback?.active && !fallback.ids.length
  const response = await apiGet('/api/maijie-mall/project-products', {
    ...values, ...(fallback?.active && !empty ? { projects: fallback.ids.join(',') } : {}),
  }, { timeoutMs: 90000 })
  if (empty) response.data = { ...response.data, items: [], total: 0,
    summary: { project_count: 0, solution_count: 0, product_count: 0, line_count: 0, amount: '0.00', missing_count: 0 } }
  return response
}
async function load({ keepSources = false } = {}) {
  window.clearTimeout(searchTimer)
  const ticket = ++sequence
  stageLookup = null
  loading.value = true; error.value = ''
  if (!keepSources) { expanded.value = new Set(); projectSearch.value = {}; sourceRows.value = {} }
  try {
    let fallback = data.value && data.value.stage_filtering !== true ? await legacyStageFilter() : null
    if (ticket !== sequence) return
    let response = await fetchProducts(params(), fallback)
    if (ticket !== sequence) return
    if (response.data.stage_filtering !== true) {
      const alreadyFiltered = Boolean(fallback)
      fallback ||= await legacyStageFilter()
      if (ticket !== sequence) return
      legacyStageOptions.value = fallback.options
      if (fallback.active && !alreadyFiltered) response = await fetchProducts(params(), fallback)
    }
    if (ticket !== sequence) return
    if (view.value === 'details') response.data.items = await withProjectStages(response.data.items)
    if (ticket !== sequence) return
    data.value = response.data
    if (tableScroll.value && !keepSources) tableScroll.value.scrollTop = 0
    if (page.value > pageCount.value) navigate({ page: String(pageCount.value) })
  } catch (reason) {
    if (ticket !== sequence) return
    data.value = null
    error.value = Number(reason?.status) === 404 ? '当前服务尚未提供项目产品统计接口，正式发布后可读取项目数据。' : reason?.message || '项目产品统计加载失败，请重试'
  } finally { if (ticket === sequence) loading.value = false }
}
async function loadSources(row, sourcePage = 1) {
  if (!sourceRows.value[row.key]) sourceRows.value[row.key] = { loading: false, error: '', items: [], page: 1, total: 0, sequence: 0 }
  const state = sourceRows.value[row.key]
  const ticket = ++state.sequence, parentSequence = sequence
  state.loading = true; state.error = ''
  try {
    const fallback = data.value?.stage_filtering === true ? null : await legacyStageFilter()
    if (ticket !== state.sequence || parentSequence !== sequence) return
    const response = await fetchProducts(params({ view: 'details', product_key: row.key,
      page: sourcePage, page_size: 10, project_q: projectSearch.value[row.key] || '' }), fallback)
    if (ticket !== state.sequence || parentSequence !== sequence) return
    response.data.items = await withProjectStages(response.data.items)
    if (ticket !== state.sequence || parentSequence !== sequence) return
    Object.assign(state, response.data)
    if (state.page > Math.max(1, Math.ceil(state.total / 10))) return loadSources(row, Math.max(1, Math.ceil(state.total / 10)))
  } catch (reason) { if (ticket === state.sequence) state.error = reason?.message || '产品来源明细加载失败' }
  finally { if (ticket === state.sequence) state.loading = false }
}
function toggle(row) {
  requestAction(() => {
    const next = new Set(expanded.value)
    if (next.has(row.key)) next.delete(row.key)
    else { next.add(row.key); loadSources(row) }
    expanded.value = next
  })
}
function searchSources(row) {
  window.clearTimeout(sourceTimers.get(row.key))
  sourceTimers.set(row.key, window.setTimeout(() => loadSources(row), 260))
}
function startEdit(row) { requestAction(() => beginEdit(row)) }
async function beginEdit(row) {
  if (!editingSupported.value) return
  notice.value = ''; editError.value = ''; editConflict.value = false; fieldErrors.value = {}; priceLookupToken.value = null
  const ticket = ++editSequence
  editingLoadingId.value = row.id
  try {
    const response = await apiGet(`/api/maijie-mall/project-products/items/${row.id}`)
    if (ticket !== editSequence) return
    const [fresh] = await withProjectStages([response.data])
    if (!authStore.hasPermission('solution.a1.edit')) {
      fresh.editable_fields = (fresh.editable_fields || []).filter(key => key !== 'a1_unit_price')
    }
    if (ticket !== editSequence) return
    if (!fresh.editable_fields?.length) { notice.value = fresh.edit_block_reason || '当前无权编辑此行'; return }
    editingRow.value = fresh
    editInitial.value = Object.fromEntries([...new Set([...fresh.editable_fields, ...(fresh.reference_price_fields || [])])]
      .map(key => [key, fresh[key] == null ? '' : String(fresh[key])]))
    Object.assign(editDraft, editInitial.value)
    editingLoadingId.value = null
    await nextTick()
    const first = fresh.editable_fields[0]
    document.getElementById(`project-product-${fresh.id}-${first}`)?.focus()
  } catch (reason) { notice.value = reason?.message || '读取最新产品行失败，请重试' }
  finally { if (ticket === editSequence) editingLoadingId.value = null }
}
function updateField(key, value) { editDraft[key] = value; delete fieldErrors.value[key]; editError.value = '' }
async function lookupRowPrices() {
  const row = editingRow.value
  if (!row?.price_lookup || busy.value) return
  lookingUp.value = true; editError.value = ''; notice.value = ''
  try {
    const response = await apiGet(`/api/maijie-mall/project-products/items/${row.id}`, { lookup_prices: '1' })
    if (response.data.revision !== row.revision) {
      editConflict.value = true
      throw new Error('此行已被更新，请重新读取后补价；当前输入已保留。')
    }
    const completion = response.data.price_completion
    if (!completion) throw new Error('当前服务暂不支持参考价查询，请稍后重试')
    let count = 0
    for (const [field, value] of Object.entries(completion.changes || {})) {
      if ([...row.editable_fields, ...(row.reference_price_fields || [])].includes(field) && normalized(field, editDraft[field]) === null && value !== null) {
        updateField(field, String(value)); count += 1
      }
    }
    priceLookupToken.value = completion.token || priceLookupToken.value
    const source = completion.status === 'archive' ? '产品档案' : '兜底库'
    notice.value = count ? `已从${source}补齐 ${count} 项参考价，点击“保存”后生效。`
      : completion.status === 'no_code' ? '这条产品没有金蝶代码，缺价保持空白。'
        : completion.status === 'unmatched' ? '产品档案和兜底库均未找到这个金蝶代码，缺价保持空白。'
          : '没有可补齐的空白价格，已填内容保持原值。'
    if (completion.conflicts?.length) notice.value += '兜底库存在价格冲突，相应字段保持空白。'
  } catch (reason) { editError.value = reason?.message || '参考价查询失败，请重试' }
  finally { lookingUp.value = false }
}
async function saveRow() {
  if (!editingRow.value || !dirty.value || busy.value) return
  fieldErrors.value = {}
  for (const [key, value] of Object.entries(changes.value)) {
    if (key === 'remark') { if (value.length > 2000) fieldErrors.value[key] = '最多 2000 字'; continue }
    if (value === null && key !== 'item_quantity') continue
    const pattern = key === 'item_quantity' ? /^\d+(?:\.\d{1,3})?$/ : /^\d+(?:\.\d{1,2})?$/
    const maximum = key === 'item_quantity' ? 99999999999.999 : 9999999999.99
    if (value === null || !pattern.test(value) || Number(value) > maximum) fieldErrors.value[key] = key === 'item_quantity' ? '填写非负数量，最多 3 位小数' : '填写非负金额，最多 2 位小数'
  }
  if (Object.keys(fieldErrors.value).length) return
  const row = editingRow.value
  saving.value = true; editError.value = ''; editConflict.value = false
  try {
    await apiPatch(`/api/maijie-mall/project-products/items/${row.id}`, { revision: row.revision, changes: changes.value,
      ...(priceLookupToken.value ? { price_lookup_token: priceLookupToken.value } : {}) })
    discard()
    notice.value = `已保存 ${row.project_name} 的 ${row.name}，方案金额及异常已重新计算。`
    await load({ keepSources: true })
    if (view.value === 'products') await Promise.all((data.value?.items || []).filter(item => expanded.value.has(item.key)).map(item => loadSources(item, sourceRows.value[item.key]?.page || 1)))
  } catch (reason) {
    editError.value = reason?.message || '本行保存失败，请重试'
    editConflict.value = Number(reason?.status) === 409
  } finally { saving.value = false }
}
function cancelEdit() { requestAction(() => {}) }
function reloadRow(row) { requestAction(() => beginEdit(row)) }
function editingProps(row) {
  return { row: editingRow.value?.id === row.id ? editingRow.value : row, editing: editingRow.value?.id === row.id,
    busy: busy.value, lookingUp: lookingUp.value, saving: saving.value, loadingEdit: editingLoadingId.value === row.id, draft: editDraft, fieldErrors: fieldErrors.value,
    error: editError.value, conflict: editConflict.value, dirty: dirty.value, editingSupported: editingSupported.value }
}
function startTableDrag(event) {
  const el = event.currentTarget
  el.dataset.dragged = 'false'
  if (event.button !== 0 || event.target.closest('button,input,textarea,select,a,[role="combobox"],.source-table-scroll')) return
  el.dataset.isDown = 'true'; el.dataset.startX = String(event.pageX); el.dataset.scrollLeft = String(el.scrollLeft)
}
function moveTableDrag(event) {
  const el = event.currentTarget
  if (el.dataset.isDown !== 'true') return
  const distance = (event.pageX - Number(el.dataset.startX)) * 1.2
  if (Math.abs(distance) > 5) { el.dataset.dragged = 'true'; event.preventDefault(); window.getSelection()?.removeAllRanges() }
  el.scrollLeft = Number(el.dataset.scrollLeft) - distance
}
function endTableDrag(event) { event.currentTarget.dataset.isDown = 'false' }
function suppressDraggedClick(event) {
  if (event.currentTarget.dataset.dragged !== 'true') return
  event.currentTarget.dataset.dragged = 'false'; event.preventDefault(); event.stopPropagation()
}
function scrollTableByKeyboard(event) {
  if (event.target !== event.currentTarget || !['ArrowLeft', 'ArrowRight'].includes(event.key)) return
  event.preventDefault(); event.currentTarget.scrollLeft += event.key === 'ArrowRight' ? 120 : -120
}
watch(view, () => { if (tableScroll.value) tableScroll.value.scrollLeft = 0; extraFiltersOpen.value = false }, { flush: 'post' })
watch(() => route.fullPath, () => {
  window.clearTimeout(searchTimer)
  if (route.path !== '/project-products') { sequence++; return }
  discard()
  draft.q = String(route.query.q || '')
  draft.projects = String(route.query.projects || '').split(',').filter(Boolean)
  draft.solutions = String(route.query.solutions || '').split(',').filter(Boolean)
  draft.stages = String(route.query.stages || '').split(',').filter(Boolean)
  for (const key of ['owner', 'status', 'missing', ...priceKeys]) draft[key] = String(route.query[key] || '')
  load()
}, { immediate: true })
onBeforeUnmount(() => {
  sequence++; editSequence++; window.clearTimeout(searchTimer)
  sourceTimers.forEach(timer => window.clearTimeout(timer))
  emit('dirty-change', false); emit('busy-change', false)
})
</script>

<template>
  <section class="project-products" aria-labelledby="project-products-title" :inert="suspended" :style="{ '--list-stage': `${stageColumnWidth}px` }">
    <header class="statistics-heading"><div><h1 id="project-products-title">项目产品统计</h1><p>汇总可见项目的产品用量，查看产品在各项目中的分布。</p></div></header>
    <div class="desktop-statistics">
      <nav class="statistics-tabs" role="tablist" aria-label="统计视角">
        <button v-for="(tab, index) in tabs" :id="`project-products-tab-${tab.value}`" :key="tab.value" type="button" role="tab"
          :aria-selected="view === tab.value" :tabindex="view === tab.value ? 0 : -1" aria-controls="project-products-panel" :disabled="busy"
          @click="changeTab(tab.value)" @keydown="tabKey($event, index)">{{ tab.label }}</button>
      </nav>
      <section id="project-products-panel" class="statistics-panel" role="tabpanel" :aria-labelledby="`project-products-tab-${view}`" :aria-busy="loading">
        <div class="statistics-toolbar">
          <div class="statistics-toolbar-heading"><h2>{{ view === 'details' ? '项目产品明细' : '产品汇总' }}</h2>
            <span v-if="data && !loading && !error" class="statistics-counts">{{ data.summary.project_count }} 个项目 · {{ data.summary.product_count }} 种产品<span v-if="editingSupported"> · {{ data.summary.missing_count }} 行待补价</span></span>
          </div>
          <div class="statistics-actions">
            <button class="list-button" type="button" :aria-pressed="draft.missing === '1'" :class="{ 'has-value': draft.missing === '1' }" :disabled="busy || Boolean(editingRow) || !editingSupported" @click="draft.missing = draft.missing === '1' ? '' : '1'; search()">仅看缺价</button>
            <button v-if="view === 'products'" class="list-button" type="button" :class="{ 'has-value': extraFilterCount }" :aria-expanded="extraFiltersOpen" aria-controls="statistics-extra-filters" @click="extraFiltersOpen = !extraFiltersOpen"><SlidersHorizontal :size="14" aria-hidden="true" />更多筛选<span v-if="extraFilterCount">{{ extraFilterCount }}</span></button>
            <button v-if="hasFilters" class="list-button reset-button" type="button" :disabled="busy" @click="reset"><RotateCcw :size="14" aria-hidden="true" />重置</button>
            <el-popover trigger="click" placement="bottom-end" :width="360">
              <template #reference><button class="list-button" type="button"><Info :size="14" aria-hidden="true" />统计口径</button></template>
              <div class="statistics-rules"><strong>产品来源</strong>
                <p>每套方案取当前已审核版本；尚无已审核版本时，取有权查看的最新保存版本。不含历史版本、个人工作草稿和辅助费用。</p>
                <strong>补录价格</strong><p>空价格标记为“待补”，0 元视为已填写。A0 / BOM 按现有权限显示；审核中的方案只读。每行保存到原方案，不新增版本。</p>
                <strong>数量与产品归并</strong><p>项目销售数量为单间数量 × 教室间数，产品销售直接取数量。相同产品及配置汇总，各项目价格分别保留；展开后逐行编辑。</p>
              </div>
            </el-popover>
            <button class="list-button" type="button" :disabled="loading || busy" @click="requestAction(() => load())"><RefreshCw :size="14" aria-hidden="true" />刷新</button>
          </div>
        </div>
        <div v-if="view === 'products' && extraFiltersOpen" id="statistics-extra-filters" class="statistics-extra-filters" role="group" aria-label="更多项目筛选">
          <label>阶段<ProjectProductStageFilter v-model="draft.stages" :disabled="busy || Boolean(editingRow)" :options="stageOptions" @change="search" /></label>
          <label>负责人<PlatformTableFilterMenu v-model="draft.owner" :disabled="busy || Boolean(editingRow)" :options="options.owners || []" searchable commit-on-select aria-label="筛选负责人" placeholder="全部负责人" @change="search" /></label>
          <label>项目状态<PlatformTableFilterMenu v-model="draft.status" :disabled="busy || Boolean(editingRow)" :options="options.statuses || []" commit-on-select aria-label="筛选项目状态" placeholder="全部状态" @change="search" /></label>
          <label>方案<PlatformTableFilterMenu v-model="draft.solutions" :disabled="busy || Boolean(editingRow)" :options="solutionOptions" multiple searchable aria-label="筛选方案" placeholder="全部当前方案" search-placeholder="搜索项目 / 方案" menu-width="380px" @change="search" /></label>
        </div>
        <div v-if="route.query.product_key" class="drilldown-notice"><span>正在查看：{{ route.query.product_name || '所选产品' }}的来源明细</span><button type="button" :disabled="busy" @click="changeTab('products')"><ArrowLeft :size="14" aria-hidden="true" />返回产品汇总</button></div>
        <p v-if="notice" class="save-notice" role="status">{{ notice }}</p>
        <p v-if="data?.crm_syncing" class="sync-notice" role="status">项目同步中，稍后刷新查看最新数据</p>
        <p v-if="data && !editingSupported" class="sync-notice" role="status">当前服务仅支持查看，行补录功能待接口发布后开放。</p>
        <div ref="tableScroll" class="statistics-table-scroll" tabindex="0" role="region" :aria-label="`${view === 'details' ? '项目产品明细' : '按产品汇总'}表格，可横向滚动`"
          @keydown="scrollTableByKeyboard" @mousedown="startTableDrag" @mousemove="moveTableDrag" @mouseup="endTableDrag" @mouseleave="endTableDrag" @click.capture="suppressDraggedClick">
          <table class="statistics-table" :class="view === 'details' ? 'details-table' : 'products-table'" :style="{ minWidth: `${columns.reduce((total, column) => total + column[2], 0)}px` }">
            <caption class="sr-only">{{ view === 'details' ? '项目产品明细，每行对应原方案中的一条产品记录' : '按产品汇总，展开关联项目可逐行补录价格' }}</caption>
            <colgroup><col v-for="column in columns" :key="column[0]" :style="{ width: `${column[2]}px` }" /></colgroup>
            <thead><tr><th v-for="column in columns" :key="column[0]" scope="col" :class="{ 'actions-heading': column[0] === 'actions' || column[0] === 'source' }">{{ column[1] }}</th></tr>
              <tr class="statistics-filter-row"><td v-for="column in columns" :key="column[0]" :class="{ 'actions-heading': column[0] === 'actions' || column[0] === 'source' }">
                <ProjectProductStageFilter v-if="column[0] === 'stage'" v-model="draft.stages" :disabled="busy || Boolean(editingRow)" :options="stageOptions" @change="search" />
                <PlatformTableFilterMenu v-else-if="column[0] === 'project'" v-model="draft.projects" :disabled="busy || Boolean(editingRow)" :options="options.projects || []" multiple searchable aria-label="筛选项目" placeholder="全部项目" search-placeholder="搜索项目 / 客户" menu-width="360px" @change="changeProjects" />
                <PlatformTableFilterMenu v-else-if="column[0] === 'owner'" v-model="draft.owner" :disabled="busy || Boolean(editingRow)" :options="options.owners || []" searchable commit-on-select aria-label="筛选负责人" placeholder="全部" @change="search" />
                <PlatformTableFilterMenu v-else-if="column[0] === 'status'" v-model="draft.status" :disabled="busy || Boolean(editingRow)" :options="options.statuses || []" commit-on-select aria-label="筛选项目状态" placeholder="全部" @change="search" />
                <PlatformTableFilterMenu v-else-if="column[0] === 'solution'" v-model="draft.solutions" :disabled="busy || Boolean(editingRow)" :options="solutionOptions" multiple searchable aria-label="筛选方案" placeholder="全部当前方案" search-placeholder="搜索项目 / 方案" menu-width="380px" @change="search" />
                <PlatformTableFilterMenu v-else-if="priceKeys.includes(column[0])" v-model="draft[column[0]]" :disabled="busy || Boolean(editingRow)" :options="priceOptions" commit-on-select :aria-label="`筛选${column[1]}`" placeholder="全部" @change="search" />
                <input v-else-if="column[0] === 'product'" v-model="draft.q" :disabled="busy || Boolean(editingRow)" class="statistics-text-filter" type="search" aria-label="产品 / 型号" placeholder="名称 / 型号 / 品牌" @input="scheduleSearch" @compositionend="scheduleSearch" @keydown.enter.prevent="search" />
              </td></tr>
            </thead>
            <tbody><template v-if="!loading && !error && data?.items.length"><template v-for="(row, index) in data.items" :key="view === 'details' ? row.id : row.key">
              <ProjectProductDataRow v-if="view === 'details'" v-bind="editingProps(row)" :columns="detailColumns" :number="(page - 1) * 25 + index + 1" :alternate="index % 2 === 1"
                @edit="startEdit" @save="saveRow" @cancel="cancelEdit" @reload="reloadRow" @field="updateField" @lookup="lookupRowPrices" @open-source="openSource" />
              <tr v-else class="statistics-data-row" :class="{ 'alternate-row': index % 2 === 1 }"><td v-for="column in columns" :key="column[0]" :class="{ numeric: numericColumns.has(column[0]), 'strong': column[0] === 'quantity', 'summary-actions': column[0] === 'source' }">
                <template v-if="column[0] === 'index'">{{ (page - 1) * 25 + index + 1 }}</template>
                <template v-else-if="column[0] === 'project'"><div class="project-tags">
                  <button v-for="project in row.projects.slice(0, 3)" :key="project.id" class="project-tag" type="button" :disabled="busy" :title="project.name" :aria-label="`查看 ${row.name} 在 ${project.name} 的明细`" @click="drilldown(row, project)">{{ project.name }}</button>
                  <button class="expand-projects" type="button" :disabled="busy" :aria-expanded="expanded.has(row.key)" :aria-controls="`contributions-${row.key}`" :aria-label="expanded.has(row.key) ? '收起项目明细' : `查看全部 ${row.project_count} 个项目明细`" @click="toggle(row)">{{ expanded.has(row.key) ? '收起' : `共 ${row.project_count} 个` }}<component :is="expanded.has(row.key) ? ChevronDown : ChevronRight" :size="13" aria-hidden="true" /></button>
                </div></template>
                <template v-else-if="column[0] === 'product'"><span class="cell-primary" :title="row.name">{{ row.name }}</span><small>{{ sourceLabels[row.source] }}{{ row.customized ? ' · 定制' : '' }}</small></template>
                <template v-else-if="column[0] === 'model'"><span class="cell-text" :title="row.model">{{ row.model || '—' }}</span><small v-if="row.configuration" :title="row.configuration">{{ row.configuration }}</small></template>
                <template v-else-if="priceKeys.includes(column[0])"><template v-if="row.price_ranges?.[column[0]]">
                  <span class="price-values">{{ row.price_ranges[column[0]].values.map(money).join(' / ') || '—' }}</span>
                  <small v-if="row.price_ranges[column[0]].distinct_count > 3">共 {{ row.price_ranges[column[0]].distinct_count }} 个价格，展开查看</small>
                  <small v-if="row.price_ranges[column[0]].missing_count" class="missing-count">{{ row.price_ranges[column[0]].missing_count }} 行待补</small>
                </template><span v-else>—</span></template>
                <template v-else-if="column[0] === 'unit'">{{ row.unit || '—' }}</template>
                <template v-else-if="column[0] === 'source'"><button class="text-link" type="button" :disabled="busy" :aria-label="`查看 ${row.name} 的全部来源明细`" :aria-expanded="expanded.has(row.key)" :aria-controls="`contributions-${row.key}`" @click="toggle(row)">{{ expanded.has(row.key) ? '收起明细' : '展开明细' }}</button></template>
                <template v-else-if="column[0] === 'amount'">{{ money(row.amount) }}</template>
                <template v-else-if="column[0] === 'unit_price'">—</template>
                <template v-else>{{ quantity(row[column[0]]) }}</template>
              </td></tr>
              <tr v-if="view === 'products' && expanded.has(row.key)" :id="`contributions-${row.key}`" class="contributions-row"><td :colspan="columns.length"><div class="contributions">
                <div class="source-toolbar"><label>搜索关联项目<input v-model="projectSearch[row.key]" type="search" :disabled="busy || Boolean(editingRow)" :aria-label="`搜索 ${row.name} 的关联项目`" placeholder="输入项目名称" @input="searchSources(row)" /></label><span>{{ sourceRows[row.key]?.total || 0 }} 条原始产品行</span></div>
                <p v-if="sourceRows[row.key]?.loading" class="source-message" role="status">正在读取来源明细…</p>
                <div v-else-if="sourceRows[row.key]?.error" class="source-message statistics-error" role="alert">{{ sourceRows[row.key].error }}<button class="list-button" type="button" :disabled="busy" @click="requestAction(() => loadSources(row))">重试</button></div>
                <div v-else class="source-table-scroll" tabindex="0" role="region" :aria-label="`${row.name}的原始产品行，可横向滚动`" @keydown="scrollTableByKeyboard">
                  <table class="statistics-table details-table" :style="{ minWidth: `${detailColumns.reduce((total, column) => total + column[2], 0)}px` }"><caption class="sr-only">{{ row.name }}的原始产品行</caption>
                    <colgroup><col v-for="column in detailColumns" :key="column[0]" :style="{ width: `${column[2]}px` }" /></colgroup>
                    <thead><tr><th v-for="column in detailColumns" :key="column[0]" scope="col" :class="{ 'actions-heading': column[0] === 'actions' }">{{ column[1] }}</th></tr></thead>
                    <tbody><ProjectProductDataRow v-for="(source, sourceIndex) in sourceRows[row.key]?.items || []" :key="source.id" v-bind="editingProps(source)" :columns="detailColumns" :number="((sourceRows[row.key]?.page || 1) - 1) * 10 + sourceIndex + 1" :alternate="sourceIndex % 2 === 1"
                      @edit="startEdit" @save="saveRow" @cancel="cancelEdit" @reload="reloadRow" @field="updateField" @lookup="lookupRowPrices" @open-source="openSource" /></tbody>
                  </table><p v-if="!sourceRows[row.key]?.items.length" class="source-message">没有匹配的原始产品行</p>
                </div>
                <nav v-if="sourceRows[row.key]?.total > 10" class="source-pagination" :aria-label="`${row.name}来源明细分页`"><button class="list-button" type="button" :disabled="busy || sourceRows[row.key].loading || sourceRows[row.key].page <= 1" @click="requestAction(() => loadSources(row, sourceRows[row.key].page - 1))">上一页明细</button><span>{{ sourceRows[row.key].page }} / {{ Math.ceil(sourceRows[row.key].total / 10) }}</span><button class="list-button" type="button" :disabled="busy || sourceRows[row.key].loading || sourceRows[row.key].page * 10 >= sourceRows[row.key].total" @click="requestAction(() => loadSources(row, sourceRows[row.key].page + 1))">下一页明细</button></nav>
              </div></td></tr>
            </template></template></tbody>
          </table>
          <div v-if="loading" class="statistics-empty" role="status">正在汇总项目产品…</div>
          <div v-else-if="error" class="statistics-empty statistics-error" role="alert"><span>{{ error }}</span><button class="list-button" type="button" :disabled="busy" @click="requestAction(() => load())">重试</button></div>
          <p v-else-if="!data?.items.length" class="statistics-empty">没有符合条件的项目产品，请调整筛选条件。</p>
        </div>
        <footer class="statistics-pagination"><span class="pagination-total">共 {{ data?.total || 0 }} 条 · 每页 25 条</span>
          <nav class="pagination-buttons" aria-label="项目产品分页"><button type="button" :disabled="loading || busy || Boolean(error) || page <= 1" @click="navigate({ page: String(page - 1) })">上一页</button>
            <template v-for="item in visiblePages" :key="item"><span v-if="typeof item === 'string'" class="pagination-ellipsis">…</span><button v-else type="button" :aria-label="`第 ${item} 页`" :aria-current="item === page ? 'page' : undefined" :disabled="loading || busy || Boolean(error)" @click="navigate({ page: String(item) })">{{ item }}</button></template>
            <button type="button" :disabled="loading || busy || Boolean(error) || page >= pageCount" @click="navigate({ page: String(page + 1) })">下一页</button>
          </nav><span v-if="data && !loading && !error" class="pagination-amount">报价合计 <strong>¥ {{ money(data.summary.amount) }}</strong></span><span class="sr-only" role="status">第 {{ page }} / {{ pageCount }} 页</span>
        </footer>
      </section>
    </div><p class="mobile-statistics-notice">请在电脑端查看项目产品统计。</p>
  </section>
</template>

<style scoped>
/* Template list metrics, mapped to the mall's existing platform palette. */
.project-products {
  --list-surface: var(--el-bg-color, #fff);
  --list-soft: var(--el-fill-color-light);
  --list-alternate: var(--el-fill-color-lighter);
  --list-border: var(--el-border-color);
  --list-grid: var(--el-border-color-light);
  --list-text: var(--el-text-color-primary);
  --list-body: var(--el-text-color-regular);
  --list-muted: var(--el-text-color-secondary);
  --list-blue: var(--el-color-primary);
  --list-blue-soft: var(--el-color-primary-light-9);
  --list-control: 32px;
  --list-row: 48px;
  --list-index: 48px;
  --list-gap: 12px;
  color: var(--list-body); min-width: 0;
}
.statistics-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; margin-bottom: 18px; }
.statistics-heading h1 { margin: 0 0 6px; color: var(--list-text); font-size: 20px; font-weight: 600; }
.statistics-heading p { color: var(--list-muted); font-size: 12px; line-height: 1.6; margin: 0; }
.desktop-statistics { display: flex; height: 100%; min-height: 0; flex-direction: column; gap: var(--list-gap); }
.statistics-tabs { display: flex; flex-shrink: 0; align-items: center; gap: 8px; }
.statistics-tabs button { height: var(--list-control); padding: 0 12px; border: 0; border-radius: 6px; background: transparent; color: var(--list-muted); font: inherit; font-size: 14px; font-weight: 600; cursor: pointer; }
.statistics-tabs button:hover { background: var(--list-border); color: var(--list-text); }
.statistics-tabs button[aria-selected=true] { background: var(--list-text); color: var(--list-surface); }
.statistics-panel { container-type: inline-size; display: flex; flex: 1; flex-direction: column; min-width: 0; min-height: 0; overflow: hidden; border: 1px solid var(--list-border); border-radius: 8px; background: var(--list-surface); box-shadow: 0 1px 2px rgb(15 23 42 / 4%); }
.statistics-toolbar { display: flex; flex-shrink: 0; justify-content: space-between; align-items: center; gap: var(--list-gap); padding: 8px 12px; border-bottom: 1px solid var(--list-border); background: linear-gradient(180deg, var(--list-surface), var(--list-soft)); }
.statistics-toolbar-heading { display: flex; min-width: 0; align-items: center; flex-wrap: wrap; gap: 4px 12px; }
.statistics-toolbar h2 { margin: 0; font-size: 14px; font-weight: 600; color: var(--list-text); white-space: nowrap; }
.statistics-counts { color: var(--list-muted); font-size: 12px; white-space: nowrap; }
.statistics-actions { display: flex; flex-shrink: 0; align-items: center; gap: 8px; }
.list-button { display: inline-flex; height: var(--list-control, 32px); align-items: center; justify-content: center; gap: 6px; padding: 0 10px; border: 1px solid var(--el-border-color); border-radius: 6px; background: var(--el-bg-color, #fff); color: var(--el-text-color-regular); font: inherit; font-size: 13px; font-weight: 500; white-space: nowrap; cursor: pointer; }
.list-button:hover { background: var(--el-fill-color-light); }
.list-button:disabled { cursor: not-allowed; opacity: .5; }
.list-button.has-value { color: var(--el-color-primary); border-color: var(--el-color-primary-light-5); background: var(--el-color-primary-light-9); }
.reset-button { background: var(--el-color-warning); border-color: var(--el-color-warning); color: #fff; }
.reset-button:hover { background: var(--el-color-warning-dark-2, #b88230); }
.statistics-extra-filters { display: flex; flex-shrink: 0; align-items: center; gap: 16px; padding: 8px 12px; border-bottom: 1px solid var(--list-grid); background: var(--list-alternate); }
.statistics-extra-filters label { display: flex; flex: 1; min-width: 0; align-items: center; gap: 8px; font-size: 12px; white-space: nowrap; }
.statistics-extra-filters label > :deep(.platform-table-filter) { flex: 1; min-width: 0; }
.statistics-rules { font-size: 13px; line-height: 1.7; color: var(--el-text-color-regular); }
.statistics-rules p { margin: 6px 0 12px; }
.statistics-rules p:last-child { margin-bottom: 0; }
.statistics-table-scroll { flex: 1; min-height: 0; min-width: 0; max-width: 100%; overflow: auto; scrollbar-width: none; cursor: grab; }
.statistics-table-scroll::-webkit-scrollbar { display: none; }
.statistics-table-scroll:active { cursor: grabbing; }
.statistics-table { width: 100%; table-layout: fixed; border-collapse: separate; border-spacing: 0; font-size: 13px; text-align: left; }
.statistics-table > thead { position: sticky; top: 0; z-index: 3; box-shadow: 0 4px 20px -8px rgb(0 0 0 / 5%); }
.statistics-table > thead > tr > th { height: 32px; padding: 6px 10px; background: var(--list-soft); color: var(--list-body); text-align: center; font-size: 13px; font-weight: 600; white-space: nowrap; }
.statistics-table > thead > tr > *, .statistics-data-row > td { border-right: 1px solid var(--list-grid); border-bottom: 1px solid var(--list-grid); }
.statistics-filter-row > td { height: 44px; padding: 6px 10px; background: var(--list-alternate); }
.statistics-text-filter, .contributions input { width: 100%; height: var(--list-control); min-width: 0; border: 1px solid var(--list-border); border-radius: 8px; background: var(--list-surface); padding: 0 8px; color: var(--list-body); font: inherit; font-size: 12px; }
.statistics-text-filter::placeholder { color: var(--list-muted); }
.statistics-data-row > td { height: var(--list-row); padding: 6px 10px; background: var(--list-surface); line-height: 18px; vertical-align: middle; }
.statistics-data-row.alternate-row > td { background: var(--list-alternate); }
.statistics-data-row:hover > td { background: var(--list-blue-soft); }
.statistics-table > thead > tr > :first-child, .statistics-data-row > td:first-child { position: sticky; left: 0; z-index: 2; }
.statistics-table > thead > tr > :nth-child(2), .statistics-data-row > td:nth-child(2) { position: sticky; left: var(--list-index); z-index: 2; box-shadow: 4px 0 12px -4px rgb(15 23 42 / 6%); }
.details-table > thead > tr > :nth-child(3) { position: sticky; left: calc(var(--list-index) + var(--list-stage)); z-index: 2; box-shadow: 4px 0 12px -4px rgb(15 23 42 / 6%); }
.statistics-data-row > td:first-child { padding: 6px 4px; text-align: center; color: var(--list-muted); font-size: 12px; font-variant-numeric: tabular-nums; }
.cell-text, .cell-primary, .statistics-data-row small { display: block; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.cell-primary { font-weight: 600; color: var(--list-text); }
.statistics-data-row small { color: var(--list-muted); font-size: 12px; line-height: 17px; }
.numeric { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.strong { font-weight: 600; color: var(--list-text); }
.text-link { border: 0; padding: 0; color: var(--list-blue); background: transparent; cursor: pointer; font: inherit; text-align: left; }
.text-link.cell-primary { font-weight: 600; }
.text-link:hover { text-decoration: underline; }
.status-tag { display: inline-flex; min-height: 24px; align-items: center; border: 1px solid var(--el-color-primary-light-8); border-radius: 999px; padding: 0 8px; color: var(--list-blue); background: var(--list-blue-soft); font-size: 12px; font-weight: 600; white-space: nowrap; }
.status-tag.is-completed { color: var(--el-color-success-dark-2); border-color: var(--el-color-success-light-8); background: var(--el-color-success-light-9); }
.status-tag.is-failed { color: var(--list-muted); border-color: var(--list-border); background: var(--list-soft); }
.project-tags { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.project-tag { max-width: 154px; min-height: 24px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; border: 1px solid var(--el-color-primary-light-8); background: var(--list-blue-soft); color: var(--el-color-primary-dark-2); border-radius: 999px; padding: 2px 9px; font: inherit; font-size: 12px; cursor: pointer; }
.project-tag:hover { border-color: var(--el-color-primary-light-5); }
.expand-projects { display: inline-flex; min-height: 24px; align-items: center; gap: 2px; padding: 0 4px; border: 0; background: transparent; color: var(--list-muted); font: inherit; font-size: 12px; cursor: pointer; }
.contributions-row > td { padding: 12px 16px; background: var(--list-soft); border-bottom: 1px solid var(--list-grid); }
.contributions { position: sticky; left: 16px; width: calc(100cqw - 32px); color: var(--list-body); }
.contributions label { display: flex; gap: 10px; align-items: center; margin-bottom: 10px; }
.contributions input { width: 240px; }
/* Original rows share the main table and row editor in both views. */
.source-toolbar { display: flex; justify-content: space-between; align-items: center; gap: 12px; font-size: 12px; }
.source-table-scroll { max-height: 340px; overflow: auto; border: 1px solid var(--list-grid); background: var(--list-surface); }
.source-pagination { display: flex; justify-content: flex-end; align-items: center; gap: 12px; margin-top: 10px; font-size: 12px; }
.source-message { display: flex; align-items: center; justify-content: center; gap: 12px; padding: 20px; color: var(--list-muted); font-size: 13px; }
.statistics-table > thead > tr > .actions-heading, .statistics-data-row > .summary-actions { position: sticky; right: 0; z-index: 2; text-align: center; box-shadow: -4px 0 12px -4px rgb(15 23 42 / 6%); }
.price-values { white-space: normal; overflow-wrap: anywhere; }
.missing-count { color: var(--el-color-warning-dark-2); }
.save-notice { margin: 0; padding: 8px 12px; background: var(--list-blue-soft); color: var(--list-blue); font-size: 12px; }
.statistics-pagination { position: relative; display: flex; flex-shrink: 0; align-items: center; justify-content: center; min-height: 48px; gap: 12px; padding: 8px 12px; border-top: 1px solid var(--list-grid); color: var(--list-muted); font-size: 12px; }
.pagination-total { position: absolute; left: 12px; }
.pagination-amount { position: absolute; right: 12px; }
.pagination-amount strong { color: var(--list-body); font-weight: 500; font-variant-numeric: tabular-nums; }
.pagination-buttons { display: flex; align-items: center; gap: 4px; padding: 2px; border: 1px solid var(--list-grid); border-radius: 6px; background: var(--list-soft); }
.pagination-buttons button { min-width: 28px; height: 26px; padding: 0 8px; border: 0; border-radius: 4px; background: transparent; color: var(--list-body); font: inherit; cursor: pointer; }
.pagination-buttons button:hover, .pagination-buttons button[aria-current=page] { color: var(--list-blue); background: var(--list-surface); }
.pagination-buttons button[aria-current=page] { box-shadow: 0 1px 3px rgb(15 23 42 / 10%); font-weight: 600; }
.pagination-buttons button:disabled { cursor: not-allowed; opacity: .4; }
.pagination-ellipsis { padding: 0 4px; }
.statistics-empty { position: sticky; left: 0; display: flex; min-height: 280px; align-items: center; justify-content: center; flex-direction: column; gap: 12px; margin: 0; padding: 24px; color: var(--list-muted); font-size: 13px; text-align: center; cursor: default; }
.statistics-error { color: var(--el-color-danger); }
.drilldown-notice { display: flex; flex-shrink: 0; align-items: center; justify-content: space-between; gap: 12px; padding: 8px 12px; border-bottom: 1px solid var(--list-grid); color: var(--list-blue); background: var(--list-blue-soft); font-size: 12px; }
.drilldown-notice button { display: flex; flex-shrink: 0; align-items: center; gap: 5px; border: 0; background: transparent; color: inherit; cursor: pointer; font: inherit; }
.sync-notice { margin: 0; padding: 6px 12px; color: var(--list-muted); font-size: 12px; }
.mobile-statistics-notice { display: none; }
.sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; }
button:focus-visible, input:focus-visible, [tabindex="0"]:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: -2px; }
@media (min-width: 768px) {
  .project-products { height: 100%; min-height: 0; overflow: hidden; }
  .statistics-heading { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0, 0, 0, 0); }
}
@media (min-width: 768px) and (max-width: 1200px) {
  .statistics-counts { width: 100%; }
  .statistics-pagination { flex-wrap: wrap; justify-content: space-between; }
  .pagination-total, .pagination-amount { position: static; }
  .pagination-buttons { order: 3; width: 100%; justify-content: center; }
}
@media (max-width: 767px) {
  .project-products { padding: 20px; }
  .desktop-statistics { display: none; }
  .mobile-statistics-notice { display: block; color: var(--list-muted); }
}
</style>
