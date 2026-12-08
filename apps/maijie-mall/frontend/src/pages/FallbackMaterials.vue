<script setup>
import { computed, onActivated, onBeforeUnmount, onDeactivated, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Database, Hash, Package, Pencil, Plus, RefreshCw, Save, Settings, Trash2, X } from '@lucide/vue'
import { PlatformDetailDrawer } from '@platform-ui'
import { ElMessageBox } from 'element-plus'
import api from '../api'
import { useAuthStore } from '../stores/auth'

const props = defineProps({ suspended: Boolean })
const emit = defineEmits(['dirty-change', 'busy-change', 'request-leave'])
const route = useRoute(), router = useRouter(), auth = useAuthStore()
const rows = ref([]), total = ref(0), batch = ref(null), canManage = ref(false), priceFields = ref([])
const loading = ref(false), error = ref(''), notice = ref(''), keyword = ref(''), state = ref('')
const opened = ref(false), selected = ref(null), editing = ref(false), creating = ref(false)
const detailLoading = ref(false), detailError = ref(''), saving = ref(false), confirming = ref(false), conflict = ref(false)
const draft = reactive({}), initial = ref({}), resolved = ref([]), fieldErrors = ref({})
const textFields = [
  { key: 'kingdee_code', label: '金蝶代码', max: 128, required: true },
  { key: 'name', label: '产品名称', max: 255, required: true },
  { key: 'model', label: '规格型号', max: 255 },
  { key: 'unit', label: '单位', max: 32 },
  { key: 'material_attribute', label: '物料属性', max: 64 },
]
const pageSize = 25
const page = computed(() => Math.max(1, Number.parseInt(route.query.page, 10) || 1))
const pageCount = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))
const dirty = computed(() => editing.value && (JSON.stringify(draft) !== JSON.stringify(initial.value) || resolved.value.length > 0))
const busy = computed(() => saving.value)
const title = computed(() => creating.value ? '新增兜底物料' : editing.value ? '编辑兜底物料' : '兜底物料详情')
let listSequence = 0, detailSequence = 0, active = true
let tableDrag = null, dragged = false
function startDrag(event) {
  dragged = false
  if (event.button !== 0 || event.target.closest('button,input,select,a,textarea,[contenteditable]')) return
  tableDrag = { x: event.clientX, scroll: event.currentTarget.scrollLeft }
}
function moveDrag(event) {
  if (!tableDrag) return
  const delta = event.clientX - tableDrag.x
  if (Math.abs(delta) > 5) { dragged = true; event.preventDefault(); window.getSelection()?.removeAllRanges() }
  event.currentTarget.scrollLeft = tableDrag.scroll - delta
}
function endDrag() { tableDrag = null }
function tableClick(event) { if (dragged) { event.preventDefault(); event.stopPropagation(); dragged = false } }
function tableKey(event) {
  if (event.target !== event.currentTarget || !['ArrowLeft', 'ArrowRight'].includes(event.key)) return
  event.preventDefault(); event.currentTarget.scrollLeft += event.key === 'ArrowRight' ? 120 : -120
}
watch(dirty, value => emit('dirty-change', value), { flush: 'sync' })
watch(busy, value => emit('busy-change', value), { flush: 'sync' })
function message(reason) { return reason?.response?.data?.message || reason?.message || '操作失败，请重试' }
function displayPrice(value) { return value === null || value === undefined || value === '' ? '未维护' : value }
function formatTime(value) { return value ? new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) : '—' }
function discard() {
  detailSequence++; opened.value = false; editing.value = false; creating.value = false
  selected.value = null; resolved.value = []; detailError.value = ''; fieldErrors.value = {}; conflict.value = false
  detailLoading.value = false
}
defineExpose({ discard })
function requestAction(action) {
  if (busy.value || confirming.value) return
  if (dirty.value) emit('request-leave', action)
  else action()
}
function close() { requestAction(discard) }
function navigate(values) {
  const query = { ...route.query, page: undefined, ...values }
  for (const key of Object.keys(query)) if (!query[key]) delete query[key]
  return router.push({ path: '/fallback-materials', query })
}
function search() { navigate({ q: keyword.value.trim(), state: state.value }) }
async function load() {
  const current = ++listSequence
  loading.value = true; error.value = ''
  try {
    const response = await api.get('/fallback-materials', { params: { q: route.query.q || '', state: route.query.state || '', page: page.value, page_size: pageSize } })
    if (current !== listSequence) return
    const data = response.data
    rows.value = data.items; total.value = data.total; batch.value = data.batch
    canManage.value = data.can_manage; priceFields.value = data.price_fields
    if (!rows.value.length && page.value > pageCount.value) navigate({ page: String(pageCount.value) })
  } catch (reason) {
    if (current !== listSequence) return
    rows.value = []; total.value = 0; canManage.value = false
    error.value = reason?.response?.status === 404 ? '兜底库管理接口尚未上线，当前预览暂不能读取或维护正式数据。' : message(reason)
  } finally { if (current === listSequence) loading.value = false }
}
function prepareDraft() {
  for (const key of Object.keys(draft)) delete draft[key]
  for (const field of textFields) draft[field.key] = selected.value?.[field.key] || ''
  for (const field of priceFields.value) draft[field.key] = String(selected.value?.prices?.[field.key] ?? '')
  initial.value = { ...draft }; resolved.value = []; fieldErrors.value = {}; detailError.value = ''; conflict.value = false
}
function create() {
  requestAction(() => { discard(); prepareDraft(); creating.value = true; editing.value = true; opened.value = true })
}
async function detail(row, edit = false) {
  const current = ++detailSequence
  opened.value = true; selected.value = row; detailLoading.value = true; detailError.value = ''; editing.value = false
  try {
    const response = await api.get(`/fallback-materials/${row.id}`)
    if (current !== detailSequence) return
    selected.value = response.data; prepareDraft(); editing.value = edit && canManage.value
  } catch (reason) { if (current === detailSequence) detailError.value = message(reason) }
  finally { if (current === detailSequence) detailLoading.value = false }
}
function beginEdit() { prepareDraft(); editing.value = true }
function validate() {
  const errors = {}
  for (const field of textFields) {
    if (field.required && !draft[field.key]?.trim()) errors[field.key] = `请填写${field.label}`
  }
  for (const field of priceFields.value) {
    const value = draft[field.key]?.trim()
    if (value && (!/^\d+(?:\.\d{1,24})?$/.test(value) || Number(value) > 9999999999.99)) errors[field.key] = '请输入有效非负金额，最多保留 24 位小数'
  }
  fieldErrors.value = errors
  return !Object.keys(errors).length
}
async function save() {
  if (saving.value || conflict.value || !validate()) return
  const payload = { batch_id: batch.value?.id, prices: {} }
  for (const field of textFields) if (creating.value || draft[field.key] !== initial.value[field.key]) payload[field.key] = draft[field.key].trim()
  for (const field of priceFields.value) if (creating.value || draft[field.key] !== initial.value[field.key] || resolved.value.includes(field.key)) payload.prices[field.key] = draft[field.key].trim() || null
  if (!creating.value) payload.revision = selected.value.revision
  saving.value = true; detailError.value = ''
  try {
    const response = creating.value ? await api.post('/fallback-materials', payload) : await api.patch(`/fallback-materials/${selected.value.id}`, payload)
    selected.value = response.data; creating.value = false; editing.value = false; prepareDraft()
    notice.value = '物料已保存，后续兜底取价使用最新数据。'; await load()
  } catch (reason) {
    detailError.value = message(reason)
    conflict.value = ['FALLBACK_REVISION_CONFLICT', 'FALLBACK_BATCH_CONFLICT'].includes(reason?.response?.data?.code)
  } finally { saving.value = false }
}
async function remove() {
  if (!selected.value || saving.value) return
  confirming.value = true
  try {
    await ElMessageBox.confirm(`删除“${selected.value.name || selected.value.kingdee_code}”后，该物料不再参与兜底取价。已保存的项目价格保持不变。`, '删除兜底物料', {
      confirmButtonText: '确认删除', cancelButtonText: '取消', type: 'warning', confirmButtonClass: 'el-button--danger',
    })
  } catch { return }
  finally { confirming.value = false }
  saving.value = true; detailError.value = ''
  try {
    await api.delete(`/fallback-materials/${selected.value.id}`, { data: { batch_id: selected.value.batch_id, revision: selected.value.revision } })
    discard(); notice.value = '物料已删除。'; await load()
  } catch (reason) { detailError.value = message(reason) }
  finally { saving.value = false }
}
function reloadDetail() { const row = selected.value; requestAction(() => { discard(); if (row) detail(row) }) }
watch(() => route.fullPath, () => {
  if (!active || route.path !== '/fallback-materials') return
  keyword.value = String(route.query.q || ''); state.value = String(route.query.state || ''); load()
}, { immediate: true })
onActivated(() => {
  if (!active) {
    active = true; keyword.value = String(route.query.q || ''); state.value = String(route.query.state || ''); load()
  }
})
onDeactivated(() => { active = false; listSequence++; discard() })
onBeforeUnmount(() => { listSequence++; detailSequence++; emit('dirty-change', false); emit('busy-change', false) })
</script>

<template>
  <section class="fallback-library" aria-labelledby="fallback-heading">
    <div class="fallback-mobile-note">请在电脑端查看和维护兜底库。</div>
    <div class="fallback-desktop">
      <header class="fallback-heading"><div><h1 id="fallback-heading">兜底库</h1><p>产品档案未找到金蝶代码时，使用这里的参考价格。</p></div>
        <div class="fallback-actions"><el-button v-if="auth.hasPermission('system.menu')" @click="router.push({ path: '/system/roles', query: { role: 'fallback_price_maintainer' } })"><Settings :size="16" />配置维护对象</el-button><el-button :loading="loading" @click="requestAction(load)"><RefreshCw :size="16" />刷新</el-button><el-button v-if="canManage" type="primary" :disabled="!batch || loading" @click="create"><Plus :size="16" />新增物料</el-button></div>
      </header>
      <div class="fallback-workspace">
        <form class="fallback-filters" aria-label="搜索兜底物料" @submit.prevent="search">
          <label class="fallback-search">搜索物料<input v-model="keyword" type="search" placeholder="金蝶代码、名称、型号、物料属性" maxlength="200" /></label>
          <label>价格状态<select v-model="state" @change="search"><option value="">全部</option><option value="conflict">价格待核对</option><option value="missing_a1">A1 未维护</option></select></label>
          <el-button type="primary" native-type="submit">查询</el-button><el-button @click="navigate({ q: undefined, state: undefined })">重置</el-button>
        </form>
        <p v-if="batch" class="fallback-source">导入来源：{{ batch.source_file }} · 原始 {{ batch.source_row_count }} 行</p>
        <p v-if="notice" role="status" class="fallback-notice">{{ notice }}</p>
        <div v-if="loading" role="status" class="fallback-state">正在加载兜底物料…</div>
        <div v-else-if="error" role="alert" class="fallback-state fallback-error"><p>{{ error }}</p><el-button @click="load">重新加载</el-button></div>
        <div v-else-if="!rows.length" role="status" class="fallback-state">{{ !batch ? '尚未导入兜底库' : route.query.q || route.query.state ? '没有符合条件的物料' : '暂无兜底物料，可新增物料' }}</div>
        <!-- Preserve row buttons during refresh so the drawer can return focus after saving. -->
        <div v-show="!loading && !error && rows.length > 0" class="fallback-table-scroll" tabindex="0" role="region" aria-label="兜底物料列表" @keydown="tableKey" @mousedown="startDrag" @mousemove="moveDrag" @mouseup="endDrag" @mouseleave="endDrag" @click.capture="tableClick">
          <table><caption class="sr-only">兜底物料，按金蝶代码排列</caption><thead><tr><th scope="col" aria-sort="ascending">金蝶代码</th><th scope="col">产品名称 / 规格型号</th><th scope="col">单位</th><th scope="col">物料属性</th><th v-for="field in priceFields" :key="field.key" scope="col" class="fallback-number">{{ field.label }}</th><th scope="col">维护记录</th><th v-if="canManage" scope="col" class="fallback-row-action">操作</th></tr></thead>
            <tbody><tr v-for="row in rows" :key="row.id"><td class="fallback-code"><button type="button" :aria-label="`查看物料 ${row.kingdee_code}`" @click="detail(row)">{{ row.kingdee_code }}</button></td><td><strong>{{ row.name || '未填写名称' }}</strong><small>{{ row.model || '—' }}</small></td><td>{{ row.unit || '—' }}</td><td>{{ row.material_attribute || '—' }}</td><td v-for="field in priceFields" :key="field.key" class="fallback-number"><span v-if="row.conflicts[field.key]" class="fallback-conflict">待核对</span><span v-else :class="{ 'fallback-muted': row.prices[field.key] == null }">{{ displayPrice(row.prices[field.key]) }}</span></td><td><span>{{ row.updated_by || 'Excel 导入' }}</span><small>{{ formatTime(row.updated_at) }}</small></td><td v-if="canManage" class="fallback-row-action"><el-button type="primary" link :aria-label="`编辑物料 ${row.kingdee_code}`" @click="requestAction(() => detail(row, true))"><Pencil :size="16" aria-hidden="true" />编辑</el-button></td></tr></tbody>
          </table>
        </div>
        <footer class="fallback-pagination"><span role="status">{{ error ? '加载失败' : `共 ${total} 条物料` }}</span><nav aria-label="兜底物料分页"><el-button :disabled="loading || !!error || page <= 1" @click="navigate({ page: String(page - 1) })">上一页</el-button><span>第 {{ page }} / {{ pageCount }} 页</span><el-button :disabled="loading || !!error || page >= pageCount" @click="navigate({ page: String(page + 1) })">下一页</el-button></nav></footer>
      </div>
    </div>
    <PlatformDetailDrawer :open="opened" labelled-by="fallback-detail-title" :suspended="props.suspended || confirming" :close-on-backdrop="!saving" :close-on-escape="!saving" @close="close">
      <form class="fallback-drawer" @submit.prevent="save">
        <header><span class="fallback-drawer-icon"><Database :size="22" /></span><div><h2 id="fallback-detail-title">{{ title }}</h2><p>{{ selected?.kingdee_code || '填写物料资料及参考价格' }}</p></div><button type="button" class="fallback-close" aria-label="关闭兜底物料详情" :disabled="saving" @click="close"><X :size="20" /></button></header>
        <div class="fallback-drawer-body">
          <p v-if="detailLoading" role="status">正在读取物料…</p>
          <template v-else>
            <section class="fallback-group"><h3><Package :size="16" />物料信息</h3><div class="fallback-fields"><label v-for="field in textFields" :key="field.key" :class="{ 'fallback-wide': field.key === 'name' }"><span>{{ field.label }}<b v-if="field.required && editing" aria-hidden="true"> *</b></span><input v-if="editing" v-model="draft[field.key]" :aria-label="field.label" :maxlength="field.max" :required="field.required" :disabled="saving" :aria-invalid="!!fieldErrors[field.key]" :aria-describedby="fieldErrors[field.key] ? `fallback-error-${field.key}` : undefined" /><strong v-else>{{ selected?.[field.key] || '—' }}</strong><small v-if="fieldErrors[field.key]" :id="`fallback-error-${field.key}`" class="fallback-error">{{ fieldErrors[field.key] }}</small></label></div></section>
            <section class="fallback-group"><h3><Hash :size="16" />参考价格</h3><p class="fallback-muted">金额单位：元。留空表示未维护，0 表示零价。含税成本不作为 BOM 价格。</p><div class="fallback-fields"><label v-for="field in priceFields" :key="field.key"><span>{{ field.label }}</span><input v-if="editing" v-model="draft[field.key]" :aria-label="field.label" type="text" inputmode="decimal" :disabled="saving" placeholder="未维护" maxlength="80" :aria-invalid="!!fieldErrors[field.key]" :aria-describedby="fieldErrors[field.key] ? `fallback-error-${field.key}` : undefined" /><strong v-else>{{ selected?.conflicts?.[field.key] ? '待核对' : displayPrice(selected?.prices?.[field.key]) }}</strong><small v-if="fieldErrors[field.key]" :id="`fallback-error-${field.key}`" class="fallback-error">{{ fieldErrors[field.key] }}</small><div v-if="selected?.conflicts?.[field.key]" class="fallback-conflict-detail"><p>原表同一代码有不同价格：</p><span v-for="item in selected.conflicts[field.key]" :key="item.row">第 {{ item.row }} 行：{{ displayPrice(item.value) }}</span><p v-if="editing">填写确认的金额后保存，或明确保留空值。</p><el-checkbox v-if="editing && !draft[field.key]" :model-value="resolved.includes(field.key)" :disabled="saving" @update:model-value="resolved = $event ? [...resolved, field.key] : resolved.filter(key => key !== field.key)">确认留空并清除冲突</el-checkbox></div></label></div></section>
            <section v-if="selected" class="fallback-group"><h3>来源与维护记录</h3><dl><dt>来源</dt><dd>{{ selected.source_rows?.length ? batch?.source_file : '手工新增' }}</dd><dt v-if="selected.source_rows?.length">原表行号</dt><dd v-if="selected.source_rows?.length">{{ selected.source_rows.join('、') }}</dd><dt>最后维护人</dt><dd>{{ selected.updated_by || 'Excel 导入' }}</dd><dt>最后维护时间</dt><dd>{{ formatTime(selected.updated_at) }}</dd></dl></section>
          </template>
        </div>
        <div v-if="detailError" role="alert" class="fallback-operation-error">{{ detailError }} <el-button v-if="selected && !saving" size="small" @click="reloadDetail">重新读取</el-button></div>
        <footer><template v-if="editing"><el-button :disabled="saving" @click="close">取消</el-button><el-button type="primary" native-type="submit" :loading="saving" :disabled="detailLoading || conflict || (!creating && !dirty)"><Save :size="16" />保存</el-button></template><template v-else><el-button :disabled="saving" @click="close">关闭</el-button><el-button v-if="canManage" type="danger" plain :disabled="detailLoading || !!detailError || saving" @click="remove"><Trash2 :size="16" />删除</el-button><el-button v-if="canManage" type="primary" :disabled="detailLoading || !!detailError || saving" @click="beginEdit"><Pencil :size="16" />编辑</el-button></template></footer>
      </form>
    </PlatformDetailDrawer>
  </section>
</template>

<style scoped>
.fallback-library { --fallback-gap: 16px; --fallback-small-gap: 8px; --fallback-font: 13px; --fallback-control-height: 36px; --fallback-table-width: 1000px; --fallback-action-width: 96px; min-width: 0; height: 100%; color: var(--el-text-color-primary); font-size: var(--fallback-font); }
.fallback-mobile-note { display: none; }.fallback-desktop { display: flex; flex-direction: column; height: 100%; min-height: 0; gap: var(--fallback-gap); }
.fallback-heading,.fallback-actions,.fallback-pagination,.fallback-pagination nav { display: flex; align-items: center; gap: var(--fallback-small-gap); }.fallback-heading,.fallback-pagination { justify-content: space-between; }.fallback-heading { flex-wrap: wrap; }.fallback-heading h1 { margin: 0; font-size: 18px; }.fallback-heading p { margin: 6px 0 0; color: var(--el-text-color-secondary); }.fallback-actions { flex-wrap: wrap; }
.fallback-workspace { display: flex; flex-direction: column; min-height: 0; flex: 1; overflow: hidden; border: 1px solid var(--el-border-color); border-radius: var(--el-border-radius-base); background: var(--el-bg-color); }
.fallback-filters { display: flex; align-items: end; gap: var(--fallback-small-gap); flex-wrap: wrap; padding: var(--fallback-gap); }.fallback-filters label { display: grid; gap: 6px; color: var(--el-text-color-secondary); font-size: 12px; }.fallback-search { flex: 1; min-width: 200px; }.fallback-filters select { min-width: 140px; }
.fallback-filters input,.fallback-filters select,.fallback-fields input { height: var(--fallback-control-height,36px); min-width: 0; width: 100%; padding: 0 10px; border: 1px solid var(--el-border-color); border-radius: var(--el-border-radius-base); background: var(--el-bg-color); color: var(--el-text-color-primary); font: inherit; }.fallback-fields input[aria-invalid="true"] { border-color: var(--el-color-danger); }
.fallback-source,.fallback-notice { margin: 0; padding: 0 var(--fallback-gap) 12px; font-size: 12px; }.fallback-source,.fallback-muted { color: var(--el-text-color-secondary); }.fallback-notice { color: var(--el-color-success); }.fallback-state { display: grid; place-content: center; justify-items: center; flex: 1; min-height: 160px; gap: var(--fallback-small-gap); padding: var(--fallback-gap); }.fallback-error { color: var(--el-color-danger); }
.fallback-table-scroll { flex: 1; min-height: 0; overflow: auto; scrollbar-width: none; }.fallback-table-scroll::-webkit-scrollbar { display: none; }.fallback-table-scroll table { width: 100%; min-width: var(--fallback-table-width); border-collapse: separate; border-spacing: 0; text-align: left; font-size: var(--fallback-font); }.fallback-table-scroll th,.fallback-table-scroll td { padding: 10px 12px; border-bottom: 1px solid var(--el-border-color-light); max-width: 270px; overflow-wrap: anywhere; }.fallback-table-scroll th { position: sticky; top: 0; z-index: 1; background: var(--el-fill-color-light); font-weight: 600; color: var(--el-text-color-secondary); }.fallback-table-scroll tr:nth-child(even) { background: var(--el-fill-color-lighter); }.fallback-table-scroll tbody tr:hover { background: var(--el-color-primary-light-9); }.fallback-table-scroll strong { font-weight: 500; }.fallback-table-scroll small { display: block; color: var(--el-text-color-secondary); margin-top: 4px; }.fallback-number { text-align: right; font-variant-numeric: tabular-nums; }.fallback-code button { padding: 0; border: 0; background: transparent; color: var(--el-color-primary); font: inherit; text-align: left; }.fallback-conflict { color: var(--el-color-warning); }.fallback-pagination { padding: 12px var(--fallback-gap); border-top: 1px solid var(--el-border-color); }.fallback-library :deep(.el-button) { margin: 0; }.fallback-library :deep(.el-button > span) { gap: 6px; }
.fallback-table-scroll tbody tr { background: var(--el-bg-color); }
.fallback-table-scroll .fallback-row-action { position: sticky; right: 0; width: var(--fallback-action-width); min-width: var(--fallback-action-width); text-align: center; white-space: nowrap; box-shadow: inset 1px 0 var(--el-border-color-light); }
.fallback-table-scroll td.fallback-row-action { z-index: 0; background: inherit; }
.fallback-table-scroll th.fallback-row-action { z-index: 2; }
.fallback-drawer { --fallback-control-height: 36px; display: flex; flex-direction: column; min-height: 0; height: 100%; font-size: 14px; color: var(--el-text-color-primary); background: var(--el-fill-color-light); }.fallback-drawer > header { display: flex; align-items: center; gap: 12px; padding: 16px; background: var(--el-bg-color); border-bottom: 1px solid var(--el-border-color); }.fallback-drawer-icon { display: grid; place-items: center; width: 40px; height: 40px; border-radius: 50%; color: var(--el-color-primary); background: var(--el-color-primary-light-9); }.fallback-drawer h2 { margin: 0; font-size: 18px; }.fallback-drawer header p { margin: 4px 0 0; color: var(--el-text-color-secondary); font-size: 12px; }.fallback-close { margin-left: auto; display: grid; place-items: center; width: 36px; height: 36px; border: 0; border-radius: 50%; background: transparent; color: var(--el-text-color-secondary); }
.fallback-drawer-body { flex: 1; min-height: 0; overflow: auto; padding: 16px; }.fallback-group { margin-bottom: 16px; padding: 16px; border: 1px solid var(--el-border-color); border-radius: var(--el-border-radius-base); background: var(--el-bg-color); }.fallback-group h3 { display: flex; align-items: center; gap: 6px; border-left: 3px solid var(--el-color-primary); padding-left: 8px; margin: 0 0 16px; font-size: 14px; }.fallback-group > p { font-size: 12px; line-height: 1.6; }.fallback-fields { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 16px; }.fallback-fields > label { min-width: 0; display: grid; align-content: start; gap: 6px; }.fallback-fields > label > span { font-size: 12px; color: var(--el-text-color-secondary); }.fallback-fields strong { font-size: 14px; overflow-wrap: anywhere; font-weight: 500; }.fallback-fields b { color: var(--el-color-danger); }.fallback-wide { grid-column: 1/-1; }.fallback-conflict-detail { color: var(--el-color-warning-dark-2); background: var(--el-color-warning-light-9); padding: 8px; border-radius: var(--el-border-radius-base); font-size: 12px; line-height: 1.6; }.fallback-conflict-detail p { margin: 0; }.fallback-conflict-detail > span { display: block; }.fallback-group dl { display: grid; grid-template-columns: auto minmax(0,1fr); gap: 8px 16px; margin: 0; font-size: 12px; }.fallback-group dt { color: var(--el-text-color-secondary); }.fallback-group dd { margin: 0; overflow-wrap: anywhere; }.fallback-drawer > footer { display: flex; justify-content: center; gap: 12px; background: var(--el-bg-color); border-top: 1px solid var(--el-border-color); padding: 12px 16px; }.fallback-operation-error { padding: 12px 16px; background: var(--el-color-danger-light-9); color: var(--el-color-danger); font-size: 13px; }.fallback-drawer :deep(.el-button) { margin: 0; }.fallback-drawer :deep(.el-button > span) { gap: 6px; }
@media (max-width: 767px) { .fallback-desktop { display: none; }.fallback-mobile-note { display: block; padding: 16px; color: var(--el-text-color-secondary); } }
</style>
