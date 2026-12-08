<script setup>
import { computed, onActivated, onBeforeUnmount, onDeactivated, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Plus, RefreshCw, X } from '@lucide/vue'
import { PlatformDetailDrawer } from '@platform-ui'
import { apiGet } from '../api'
import ProductProposalDetailDrawer from '../components/ProductProposalDetailDrawer.vue'
import ProductFeedbackCreateForm from '../components/ProductFeedbackCreateForm.vue'
import { mallProductRequirementDisplayTitle, mallProductRequirementStage, mallProductRequirementStages } from '../utils/productFeedback'

const route = useRoute()
const router = useRouter()
const props = defineProps({ suspended: Boolean })
const emit = defineEmits(['dirty-change', 'busy-change', 'request-leave'])
const creating = ref(false)
const createForm = ref(null)
const saving = ref(false)
const previewing = ref(false)
const notice = ref('')
function discard() {
  createForm.value?.resetForm()
  creating.value = false
  emit('dirty-change', false)
}
function closeCreate() { if (!saving.value) emit('request-leave', discard) }
function created() {
  discard()
  notice.value = '提议已提交，等待审核'
  load()
}
defineExpose({ discard })
const rows = ref([])
const loading = ref(false)
const error = ref('')
const selected = ref(null)
const draft = reactive({ q: '', product: '', submitter: '', stage: '' })
const scope = computed(() => route.query.scope === 'mine' ? 'mine' : 'all')
const stages = computed(() => mallProductRequirementStages(scope.value))
const pageSize = 25
let sequence = 0
let active = true
const matches = (value, query) => String(value || '').toLocaleLowerCase().includes(String(query || '').trim().toLocaleLowerCase())
const filtered = computed(() => rows.value.filter(row => (
  matches([row.title, row.requirementNo, row.description, row.expectedOutcome].join(' '), route.query.q)
  && matches([row.mallProductName, row.mallProductModel, row.product?.name, row.product?.productDomain, row.product?.categoryA, row.product?.categoryB, row.product?.levelFour].join(' '), route.query.product)
  && matches([row.createdByName, row.createdByUserId].join(' '), route.query.submitter)
  && (!route.query.stage || mallProductRequirementStage(row.stage) === route.query.stage)
)))
const pageCount = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize)))
const page = computed(() => Math.min(pageCount.value, Math.max(1, Number.parseInt(route.query.page, 10) || 1)))
const visible = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
function navigate(values) {
  const query = { ...route.query, page: undefined, ...values }
  for (const key of Object.keys(query)) if (!query[key]) delete query[key]
  selected.value = null
  return router.push({ path: '/product-proposals', query })
}
function search() { navigate({ ...draft }) }
function reset() { navigate({ q: undefined, product: undefined, submitter: undefined, stage: undefined }) }
function changeScope(value) { navigate({ scope: value === 'mine' ? 'mine' : undefined, stage: undefined }) }
function formatTime(value) {
  return value && !Number.isNaN(Date.parse(value))
    ? new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) : '—'
}
function stageType(value) {
  if (value === '已完成') return 'success'
  if (value === '已驳回') return 'danger'
  if (['待审核', '暂停'].includes(value)) return 'warning'
  return 'info'
}
async function load() {
  const current = ++sequence
  loading.value = true
  error.value = ''
  selected.value = null
  rows.value = []
  try {
    const response = await apiGet('/api/maijie-mall/product-requirements/overview', { scope: scope.value }, { timeoutMs: 90000 })
    if (current !== sequence) return
    rows.value = response.data.items
  } catch (reason) {
    if (current === sequence) error.value = reason instanceof Error ? reason.message : '产品提议加载失败'
  } finally {
    if (current === sequence) loading.value = false
  }
}
watch(() => route.query, query => {
  for (const key of Object.keys(draft)) draft[key] = String(query[key] || '')
  selected.value = null
}, { immediate: true })
watch(scope, () => { if (active && route.path === '/product-proposals') load() })
onMounted(load)
onDeactivated(() => { active = false; sequence += 1; selected.value = null })
onActivated(() => { if (!active) { active = true; load() } })
onBeforeUnmount(() => { sequence += 1 })
</script>

<template>
  <section class="product-proposals" aria-labelledby="product-proposals-heading">
    <header class="proposals-heading">
      <div><h1 id="product-proposals-heading">产品提议</h1><p>汇总商城产品和分类的提议及处理进度</p></div>
      <el-button :loading="loading" @click="load"><RefreshCw v-if="!loading" :size="15" aria-hidden="true" />刷新</el-button>
    </header>
    <div class="proposals-workspace">
      <div class="proposals-tab-row"><nav class="proposals-tabs" aria-label="产品提议范围">
        <button type="button" :aria-current="scope === 'all' ? 'page' : undefined" @click="changeScope('all')">全部提议</button>
        <button type="button" :aria-current="scope === 'mine' ? 'page' : undefined" @click="changeScope('mine')">我的提议</button>
      </nav>
      <el-button class="proposal-create-button" type="primary" @click="creating = true; notice = ''"><Plus :size="15" aria-hidden="true" />新增提议</el-button></div>
      <p v-if="notice" class="proposals-notice" role="status">{{ notice }}</p>
      <form class="proposals-filters" aria-label="筛选产品提议" @submit.prevent="search">
        <label class="proposals-keyword">搜索提议<input v-model="draft.q" type="search" placeholder="名称、编号或需求内容" /></label>
        <label>产品 / 系列<input v-model="draft.product" type="search" placeholder="产品名称、型号或系列" /></label>
        <label>提交人<input v-model="draft.submitter" type="search" placeholder="姓名或员工 ID" /></label>
        <div class="proposals-stage-field"><label for="product-proposals-stage">状态</label><select id="product-proposals-stage" v-model="draft.stage" @change="search"><option value="">全部状态</option><option v-for="stage in stages" :key="stage" :value="stage">{{ stage }}</option></select></div>
        <div class="proposals-filter-actions"><el-button type="primary" native-type="submit">查询</el-button><el-button @click="reset">重置</el-button></div>
      </form>
      <p class="proposals-scope-note">{{ scope === 'all' ? '全部提议不含已驳回记录；本人被驳回的提议可在“我的提议”查看。' : '显示本人针对商城产品创建的提议，包含已驳回记录。' }}</p>
      <div v-if="loading" class="proposals-state" role="status">正在加载产品提议…</div>
      <div v-else-if="error" class="proposals-state proposals-error" role="alert"><p>{{ error }}</p><el-button @click="load">重新加载</el-button></div>
      <div v-else-if="!visible.length" class="proposals-state" role="status">{{ rows.length ? '没有符合筛选条件的产品提议' : '暂无产品提议' }}</div>
      <div v-else class="proposals-table-scroll" tabindex="0" role="region" aria-label="产品提议列表">
        <table class="proposals-table">
          <caption class="sr-only">产品提议，按提交时间从新到旧排列</caption>
          <colgroup><col class="proposal-title-col" /><col class="proposal-product-col" /><col class="proposal-stage-col" /><col class="proposal-person-col" /><col class="proposal-date-col" /></colgroup>
          <thead><tr><th scope="col">提议</th><th scope="col">产品 / 分类</th><th scope="col">状态</th><th scope="col">提交人</th><th scope="col" aria-sort="descending">提交时间</th></tr></thead>
          <tbody><tr v-for="row in visible" :key="row.requirementId">
            <td><button type="button" class="proposal-title" :aria-label="`查看提议：${mallProductRequirementDisplayTitle(row)}`" @click="selected = row">{{ mallProductRequirementDisplayTitle(row) }}</button><span class="proposal-secondary">{{ row.requirementNo }}</span></td>
            <td>{{ row.mallProductName || row.product?.name || '—' }}<span v-if="row.productScopeLevel && row.productScopeLevel !== 'product'" class="proposal-secondary">分类提议</span><span v-else-if="row.mallProductModel" class="proposal-secondary">{{ row.mallProductModel }}</span></td>
            <td><el-tag :type="stageType(mallProductRequirementStage(row.stage))" size="small">{{ mallProductRequirementStage(row.stage) || '待审核' }}</el-tag></td>
            <td>{{ row.createdByName || row.createdByUserId || '—' }}</td><td class="proposal-date">{{ formatTime(row.createdAt) }}</td>
          </tr></tbody>
        </table>
      </div>
      <footer class="proposals-pagination">
        <span role="status">{{ loading ? '加载中' : error ? '加载失败' : `共 ${filtered.length} 条提议` }}</span>
        <nav aria-label="提议分页"><el-button :disabled="loading || Boolean(error) || page <= 1" @click="navigate({ page: String(page - 1) })">上一页</el-button><span>第 {{ page }} / {{ pageCount }} 页</span><el-button :disabled="loading || Boolean(error) || page >= pageCount" @click="navigate({ page: String(page + 1) })">下一页</el-button></nav>
      </footer>
    </div>
    <ProductProposalDetailDrawer :record="selected" @close="selected = null" />
    <PlatformDetailDrawer :open="creating" labelled-by="create-product-proposal-title" :suspended="props.suspended || previewing" @close="closeCreate">
      <div class="proposal-create-drawer">
        <header><h2 id="create-product-proposal-title">新增提议</h2><button type="button" aria-label="关闭新增提议" :disabled="saving" @click="closeCreate"><X :size="20" /></button></header>
        <ProductFeedbackCreateForm v-if="creating" ref="createForm" active choose-scope @cancel="closeCreate" @created="created"
          @dirty-change="emit('dirty-change', $event)" @busy-change="saving = $event; emit('busy-change', $event)" @preview-change="previewing = $event" />
      </div>
    </PlatformDetailDrawer>
  </section>
</template>

<style scoped>
.product-proposals { --proposals-gap: 16px; --proposals-font-size: 13px; display: flex; flex-direction: column; gap: var(--proposals-gap); min-width: 0; height: 100%; color: var(--el-text-color-primary); font-size: var(--proposals-font-size); }
.proposals-heading { display: flex; align-items: center; justify-content: space-between; gap: var(--proposals-gap); }
.proposals-heading h1 { margin: 0; font-size: 18px; font-weight: 700; }
.proposals-heading p { margin: 6px 0 0; color: var(--el-text-color-secondary); }
.proposals-heading .el-button { gap: 6px; }
.proposals-workspace { display: flex; flex-direction: column; min-height: 0; flex: 1; overflow: hidden; border: 1px solid var(--el-border-color); border-radius: var(--el-border-radius-base); background: var(--el-bg-color); }
.proposals-tab-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px var(--proposals-gap); border-bottom: 1px solid var(--el-border-color); }
.proposals-tabs { display: flex; gap: 8px; }
.proposal-create-button { gap: 6px; }
.proposals-notice { margin: 12px var(--proposals-gap) 0; color: var(--el-color-success); }
.proposal-create-drawer { display: flex; flex-direction: column; width: 100%; height: 100%; min-height: 0; background: var(--el-bg-color); }
.proposal-create-drawer > header { display: flex; justify-content: space-between; align-items: center; padding: 16px; border-bottom: 1px solid var(--el-border-color); }
.proposal-create-drawer h2 { margin: 0; font-size: 17px; }.proposal-create-drawer > header button { display: grid; place-items: center; width: 36px; height: 36px; border: 0; border-radius: 50%; background: transparent; color: var(--el-text-color-secondary); }
.proposals-tabs button { min-height: 32px; padding: 0 14px; border: 0; border-radius: var(--el-border-radius-base); background: transparent; color: var(--el-text-color-regular); }
.proposals-tabs button[aria-current] { background: var(--el-text-color-primary); color: var(--el-bg-color); }
.proposals-filters { display: flex; align-items: flex-end; flex-wrap: wrap; gap: 12px; padding: var(--proposals-gap); }
.proposals-filters > label, .proposals-stage-field { display: grid; flex: 1 1 120px; min-width: 0; gap: 6px; color: var(--el-text-color-secondary); font-size: 12px; }
.proposals-filters .proposals-keyword { flex-basis: 180px; }
.proposals-filter-actions { display: flex; gap: 8px; }
.proposals-filters input, .proposals-filters select { width: 100%; min-width: 0; height: 36px; padding: 0 10px; border: 1px solid var(--el-border-color); border-radius: var(--el-border-radius-base); background: var(--el-bg-color); color: var(--el-text-color-primary); font-size: var(--proposals-font-size); }
.proposals-filters .el-button { height: 36px; margin: 0; }
.proposals-scope-note { margin: 0; padding: 0 var(--proposals-gap) 12px; color: var(--el-text-color-secondary); font-size: 12px; }
.proposals-state { display: grid; flex: 1; align-content: center; justify-items: center; gap: 12px; min-height: 150px; padding: var(--proposals-gap); color: var(--el-text-color-secondary); }
.proposals-state p { margin: 0; }
.proposals-error { color: var(--el-color-danger); }
.proposals-table-scroll { min-height: 0; flex: 1; overflow: auto; }
.proposals-table { width: 100%; table-layout: fixed; border-collapse: separate; border-spacing: 0; text-align: left; font-size: var(--proposals-font-size); line-height: 1.5; }
.proposal-title-col { width: 32%; }.proposal-product-col { width: 25%; }.proposal-stage-col { width: 11%; }.proposal-person-col { width: 12%; }.proposal-date-col { width: 20%; }
.proposals-table th, .proposals-table td { padding: 8px 12px; border-bottom: 1px solid var(--el-border-color-light); overflow-wrap: anywhere; vertical-align: middle; }
.proposals-table th { position: sticky; top: 0; z-index: 1; background: var(--el-fill-color-light); color: var(--el-text-color-secondary); font-weight: 600; }
.proposals-table tbody tr:nth-child(even) { background: var(--el-fill-color-lighter); }
.proposals-table tbody tr:hover { background: var(--el-color-primary-light-9); }
.proposal-title { display: block; width: 100%; border: 0; padding: 0; background: transparent; color: var(--el-color-primary); text-align: left; font-weight: 600; line-height: 1.5; overflow-wrap: anywhere; }
.proposal-secondary { display: block; margin-top: 4px; color: var(--el-text-color-secondary); font-size: 12px; }
.proposal-date { font-variant-numeric: tabular-nums; }
.proposals-pagination, .proposals-pagination nav { display: flex; align-items: center; gap: 12px; }
.proposals-pagination { flex-shrink: 0; justify-content: space-between; padding: 12px var(--proposals-gap); border-top: 1px solid var(--el-border-color); }
.proposals-pagination nav .el-button { margin: 0; }
</style>
