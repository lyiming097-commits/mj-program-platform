<template>
  <div class="discount-page">
    <ProductWorkspaceTabs />

    <header class="page-head">
      <div>
        <span class="eyebrow">商品管理</span>
        <h1><component :is="productConfig.icon" :size="21" />{{ productConfig.label }}管理</h1>
        <p>{{ productConfig.label }}仅在商城本地维护，不需要产品档案分类，也不会回写产品档案。</p>
      </div>
      <div class="head-actions">
        <el-button
          v-if="productConfig.allowArchiveImport"
          plain
          data-ai-action="custom-product.archive-import.open"
          @click="openSourceDrawer"
        ><Database :size="16" />从产品档案录入</el-button>
        <el-button type="primary" @click="router.push(productConfig.editPath)"><Plus :size="16" />手工新增</el-button>
      </div>
    </header>

    <section class="list-panel">
      <div class="panel-head">
        <div><strong>{{ productConfig.label }}列表</strong><span>共 {{ total }} 件</span></div>
        <label class="search-field"><Search :size="15" /><input v-model="keyword" type="search" placeholder="搜索名称、品牌或型号" /><button v-if="keyword" type="button" @click="keyword = ''"><X :size="14" /></button></label>
      </div>

      <div class="table-scroll" v-loading="loading">
        <table class="product-table">
          <thead><tr><th>商品信息</th><th>价格</th><th>状态</th><th>更新时间</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="item in products" :key="item.id">
              <td><div class="product-cell"><div class="thumb"><el-image v-if="imageUrl(item)" :src="imageUrl(item)" fit="cover" /><component :is="productConfig.icon" v-else :size="19" /></div><div><strong>{{ item.name }}</strong><span>{{ [item.brand, item.model, item.sku].filter(Boolean).join(' · ') || '品牌型号待补充' }}</span></div></div></td>
              <td><strong class="price-value">{{ formatPrice(item.guide_price) }}</strong><span class="sub-value">成本 {{ formatPrice(item.cost_price) }}</span></td>
              <td><span class="status-badge" :class="`is-${item.status}`"><i></i>{{ statusLabel(item.status) }}</span></td>
              <td class="date-cell">{{ formatDate(item.updated_at) }}</td>
              <td><div class="row-actions"><el-button link type="primary" @click="router.push(`${productConfig.editPath}/${item.id}`)"><Edit3 :size="15" />编辑</el-button><el-button link type="warning" v-if="item.status === 'active'" :loading="updatingId === item.id" @click="changeStatus(item, 'inactive')">下架</el-button><el-button link type="success" v-else :loading="updatingId === item.id" @click="changeStatus(item, 'active')">上架</el-button><el-button link type="danger" @click="removeProduct(item)"><Trash2 :size="15" /></el-button></div></td>
            </tr>
            <tr v-if="!loading && !products.length"><td colspan="5" class="empty-cell">当前没有{{ productConfig.label }}</td></tr>
          </tbody>
        </table>
      </div>
      <div class="pagination-wrapper" v-if="total > pagination.page_size"><el-pagination v-model:current-page="pagination.page" :page-size="pagination.page_size" :total="total" layout="total, prev, pager, next" @current-change="loadProducts" /></div>
    </section>

    <el-drawer
      v-model="sourceDrawerVisible"
      title="从产品档案录入"
      direction="rtl"
      size="78vw"
      resizable
      append-to-body
      modal
      :z-index="2300"
      :close-on-click-modal="true"
      :close-on-press-escape="!sourceSubmitting"
      :before-close="beforeCloseSourceDrawer"
      class="custom-product-import-drawer"
      modal-class="custom-product-import-mask"
      @closed="resetSourceDrawer"
    >
      <template #header>
        <div class="source-drawer-heading">
          <span class="source-drawer-icon"><Database :size="20" /></span>
          <div>
            <small>定制商品</small>
            <h2>从产品档案录入</h2>
            <p>选择产品后，将复制为可独立维护的定制商品，不会回写产品档案。</p>
          </div>
        </div>
      </template>

      <div class="source-drawer-shell">
        <div class="source-picker-toolbar">
          <label class="source-toolbar-field source-search-field">
            <span class="source-toolbar-label">搜索产品</span>
            <el-input
              ref="sourceSearchInput"
              v-model="sourceKeyword"
              clearable
              placeholder="输入产品名称、品牌、型号或编码"
              data-testid="custom-product.archive-import.search"
            >
              <template #prefix><Search :size="15" /></template>
            </el-input>
          </label>
          <div class="source-toolbar-field source-catalog-field">
            <span class="source-toolbar-label">产品分类</span>
            <div class="source-catalog-picker">
              <el-select :model-value="sourceTopCategoryId" clearable filterable placeholder="一级分类" aria-label="一级分类" @change="selectSourceTopCategory">
                <el-option v-for="item in sourceCatalogs" :key="item.id" :label="item.name" :value="item.id" />
              </el-select>
              <el-select :model-value="sourceSecondCategoryId" clearable filterable placeholder="二级分类" aria-label="二级分类" :disabled="!sourceTopCategoryId" @change="selectSourceSecondCategory">
                <el-option v-for="item in sourceSecondCategories" :key="item.id" :label="item.name" :value="item.id" />
              </el-select>
              <el-select :model-value="sourceThirdCategoryId" clearable filterable placeholder="三级分类" aria-label="三级分类" :disabled="!sourceSecondCategoryId" @change="selectSourceThirdCategory">
                <el-option v-for="item in sourceThirdCategories" :key="item.id" :label="item.name" :value="item.id" />
              </el-select>
            <el-select v-if="desktopCategories && sourceFourthCategories.length" :model-value="sourceFourthCategoryId" clearable filterable placeholder="子分类" aria-label="子分类" :disabled="!sourceThirdCategoryId" @change="selectSourceFourthCategory">
                <el-option v-for="item in sourceFourthCategories" :key="item.id" :label="item.name" :value="item.id" />
              </el-select>
            </div>
          </div>
          <el-tooltip content="刷新产品">
            <el-button class="source-refresh-button" plain :loading="sourceLoading" aria-label="刷新产品" @click="refreshSourceOptions"><RefreshCw :size="15" /></el-button>
          </el-tooltip>
        </div>

        <p v-if="sourceResultMessage" class="source-result-message" role="status">{{ sourceResultMessage }}</p>
        <div v-if="sourceError" class="source-error" role="alert">
          <span>{{ sourceError }}</span>
          <el-button link type="primary" @click="loadSourceOptions">重新加载</el-button>
        </div>
        <p v-if="sourceCategoryError" class="source-category-error" role="status">{{ sourceCategoryError }}</p>

        <section class="source-product-grid" v-loading="sourceLoading" aria-label="可录入为定制商品的产品档案">
          <article
            v-for="item in sourceProducts"
            :key="item.product_archive_id"
            class="source-product-card"
            :class="{ selected: isSourceSelected(item), imported: item.already_imported }"
          >
            <button
              v-if="!item.already_imported"
              type="button"
              class="source-card-hit-area"
              :aria-label="`${isSourceSelected(item) ? '取消选择' : '选择'}${item.name}`"
              :aria-pressed="isSourceSelected(item)"
              :disabled="sourceSubmitting"
              @click="toggleSourceProduct(item)"
            ></button>
            <div class="source-card-image">
              <el-image v-if="imageUrl(item)" :src="imageUrl(item)" :alt="`${item.name}产品图片`" fit="contain" />
              <div v-else class="source-image-placeholder"><Database :size="28" /></div>
            </div>
            <div class="source-card-copy">
              <div class="source-card-context">
                <span :title="sourceCategoryPath(item)">{{ sourceCategoryPath(item) }}</span>
                <em :class="`is-${item.status}`">{{ sourceStatusLabel(item.status) }}</em>
              </div>
              <h3 :title="item.name">{{ item.name }}</h3>
              <p :title="sourceProductMeta(item)">{{ sourceProductMeta(item) }}</p>
              <div class="source-card-footer">
                <div>
                  <small>指导价 / {{ item.unit || '件' }}</small>
                  <strong>{{ formatPrice(item.guide_price) }}</strong>
                </div>
                <div class="source-card-actions">
                  <template v-if="item.already_imported">
                    <span class="source-badge imported">已录入</span>
                    <el-button plain :aria-label="`编辑已录入的${item.name}`" @click="openImportedProduct(item)"><Edit3 :size="14" />编辑</el-button>
                  </template>
                  <el-button
                    v-else
                    plain
                    :type="isSourceSelected(item) ? 'success' : 'primary'"
                    :disabled="sourceSubmitting"
                    :aria-label="`${isSourceSelected(item) ? '取消选择' : '选择'}${item.name}`"
                    @click="toggleSourceProduct(item)"
                  >
                    <Check v-if="isSourceSelected(item)" :size="15" /><Plus v-else :size="15" />
                    {{ isSourceSelected(item) ? '已选择' : '选择' }}
                  </el-button>
                </div>
              </div>
            </div>
          </article>

          <div v-if="!sourceLoading && !sourceProducts.length && !sourceError" class="source-picker-empty">
            <el-empty description="没有找到符合条件的产品档案" :image-size="72">
              <el-button plain @click="resetSourceFilters">查看全部产品</el-button>
            </el-empty>
          </div>
        </section>

        <div class="source-pagination">
          <span>共 {{ sourceTotal }} 个产品</span>
          <el-pagination
            v-if="sourceTotal > sourcePagination.page_size"
            v-model:current-page="sourcePagination.page"
            :page-size="sourcePagination.page_size"
            :total="sourceTotal"
            layout="prev, pager, next"
            background
            @current-change="loadSourceOptions"
          />
        </div>
      </div>

      <template #footer>
        <div class="source-confirm-bar">
          <span>已选择 <strong>{{ sourceSelectedList.length }}</strong> 项产品</span>
          <el-button
            type="primary"
            :disabled="!sourceSelectedList.length || sourceSubmitting"
            :loading="sourceSubmitting"
            data-ai-action="custom-product.archive-import.confirm"
            @click="confirmSourceSelection"
          >{{ sourceSubmitting ? sourceSubmitProgress : `确认录入 ${sourceSelectedList.length} 项定制商品` }}</el-button>
        </div>
      </template>
    </el-drawer>
  </div>
</template>

<script setup>
import { displayCategoryPath, storefrontCategoryTree, useDesktopCategoryControls } from '../utils/categoryDesktop'
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { BadgePercent, Check, Database, Edit3, PackagePlus, Plus, RefreshCw, Search, Trash2, X } from 'lucide-vue-next'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'
import api from '../api'
import ProductWorkspaceTabs from '../components/ProductWorkspaceTabs.vue'
import { confirmDiscardChanges } from '../utils/unsavedChanges'

const desktopCategories = useDesktopCategoryControls()

const router = useRouter()
const route = useRoute()
const productConfig = computed(() => route.path.startsWith('/admin/custom-products')
  ? {
      label: '定制商品',
      endpoint: '/custom-products',
      editPath: '/admin/custom-products/edit',
      icon: PackagePlus,
      allowArchiveImport: true,
    }
  : {
      label: '折扣商品',
      endpoint: '/discount-products',
      editPath: '/admin/discount-products/edit',
      icon: BadgePercent,
      allowArchiveImport: false,
    })
const loading = ref(false)
const products = ref([])
const total = ref(0)
const keyword = ref('')
const updatingId = ref(null)
const pagination = reactive({ page: 1, page_size: 20 })
const sourceDrawerVisible = ref(false)
const sourceSearchInput = ref(null)
const sourceLoading = ref(false)
const sourceProducts = ref([])
const sourceTotal = ref(0)
const sourceKeyword = ref('')
const sourceError = ref('')
const sourceCategoryError = ref('')
const sourceResultMessage = ref('')
const sourceSubmitting = ref(false)
const sourceSubmitCurrent = ref(0)
const sourceSubmitTotal = ref(0)
const sourceSelectedProducts = ref(new Map())
const archiveSourceCatalogs = ref([])
const sourceCatalogs = computed(() => desktopCategories.value ? storefrontCategoryTree(archiveSourceCatalogs.value) : archiveSourceCatalogs.value)
const sourceTopCategoryId = ref(null)
const sourceSecondCategoryId = ref(null)
const sourceThirdCategoryId = ref(null)
const sourceFourthCategoryId = ref(null)
const sourcePagination = reactive({ page: 1, page_size: 24 })
let searchTimer = null
let sourceSearchTimer = null
let sourceRequestSequence = 0
const DEFAULT_SOURCE_TOP_CATEGORY_NAME = '自制设备'

const sourceSecondCategories = computed(() => (
  sourceCatalogs.value.find(item => String(item.id) === String(sourceTopCategoryId.value))?.children || []
))
const sourceThirdCategories = computed(() => (
  sourceSecondCategories.value.find(item => String(item.id) === String(sourceSecondCategoryId.value))?.children || []
))
const sourceFourthCategories = computed(() => sourceThirdCategories.value.find(item => Number(item.id) === Number(sourceThirdCategoryId.value))?.children || [])
const selectedSourceCategoryId = computed(() => (
  sourceFourthCategoryId.value || sourceThirdCategoryId.value || sourceSecondCategoryId.value || sourceTopCategoryId.value || null
))
const sourceSelectedList = computed(() => [...sourceSelectedProducts.value.values()])
const sourceSubmitProgress = computed(() => (
  sourceSubmitTotal.value
    ? `正在录入 ${sourceSubmitCurrent.value}/${sourceSubmitTotal.value}`
    : '正在录入'
))

function imageUrl(item) {
  return Array.isArray(item?.image_urls) ? item.image_urls[0] || '' : item?.image_url || ''
}

function formatPrice(value) { return value == null ? '--' : `¥${Number(value).toLocaleString('zh-CN', { minimumFractionDigits: 2 })}` }
function formatDate(value) { return value ? String(value).replace('T', ' ').substring(0, 16) : '--' }
function statusLabel(value) { return ({ active: '已上架', draft: '草稿', inactive: '已下架' })[value] || value || '--' }
function sourceStatusLabel(value) { return ({ active: '在售', draft: '草稿', inactive: '已淘汰' })[value] || value || '--' }
function sourceCategoryPath(item) { return Array.isArray(item?.category_path) && item.category_path.length ? (desktopCategories.value ? displayCategoryPath(item.category_path) : item.category_path).join(' / ') : '未分类' }
function sourceProductMeta(item) { return [item?.brand, item?.model, item?.kingdee_code || item?.sku].filter(Boolean).join(' · ') || '品牌型号待补充' }
function requestErrorMessage(error, fallback) { return String(error?.response?.data?.message || error?.message || fallback) }

async function loadProducts() {
  loading.value = true
  try {
    const params = { page: pagination.page, page_size: pagination.page_size }
    if (keyword.value.trim()) params.keyword = keyword.value.trim()
    const response = await api.get(productConfig.value.endpoint, { params })
    products.value = response.data?.items || []
    total.value = response.data?.total || 0
  } finally { loading.value = false }
}

function scheduleSearch() {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => { pagination.page = 1; loadProducts() }, 280)
}

async function loadSourceOptions() {
  if (!sourceDrawerVisible.value || !productConfig.value.allowArchiveImport) return
  const requestSequence = ++sourceRequestSequence
  sourceLoading.value = true
  sourceError.value = ''
  try {
    const params = { page: sourcePagination.page, page_size: sourcePagination.page_size }
    if (sourceKeyword.value.trim()) params.keyword = sourceKeyword.value.trim()
    if (selectedSourceCategoryId.value) params.category_id = selectedSourceCategoryId.value
    const response = await api.get(`${productConfig.value.endpoint}/source-options`, { params })
    if (requestSequence !== sourceRequestSequence) return
    sourceProducts.value = response.data?.items || []
    sourceTotal.value = response.data?.total || 0
  } catch (error) {
    if (requestSequence !== sourceRequestSequence) return
    sourceProducts.value = []
    sourceTotal.value = 0
    sourceError.value = requestErrorMessage(error, '产品档案加载失败，请重试')
  } finally {
    if (requestSequence === sourceRequestSequence) sourceLoading.value = false
  }
}

async function loadSourceCatalogs({ selectDefault = false } = {}) {
  sourceCategoryError.value = ''
  try {
    const response = await api.get('/categories', { params: { local_only: 'true' } })
    archiveSourceCatalogs.value = Array.isArray(response.data) ? response.data : []
    if (selectDefault && !sourceTopCategoryId.value) {
      const defaultCategory = sourceCatalogs.value.find(item => (
        String(item?.name || '').trim() === DEFAULT_SOURCE_TOP_CATEGORY_NAME
      ))
      sourceTopCategoryId.value = defaultCategory?.id ?? null
    }
  } catch (error) {
    archiveSourceCatalogs.value = []
    sourceCategoryError.value = requestErrorMessage(error, '产品分类加载失败，仍可通过搜索选择产品')
  }
}

async function openSourceDrawer() {
  sourceKeyword.value = ''
  sourcePagination.page = 1
  sourceError.value = ''
  sourceCategoryError.value = ''
  sourceResultMessage.value = ''
  sourceSelectedProducts.value = new Map()
  sourceTopCategoryId.value = null
  sourceSecondCategoryId.value = null
  sourceThirdCategoryId.value = null
  sourceFourthCategoryId.value = null
  sourceDrawerVisible.value = true
  await nextTick()
  sourceSearchInput.value?.focus?.()
  await loadSourceCatalogs({ selectDefault: true })
  await loadSourceOptions()
}

async function beforeCloseSourceDrawer(done) {
  if (sourceSubmitting.value) return
  if (sourceSelectedList.value.length && !(await confirmDiscardChanges({
    message: '当前选择的产品尚未录入，退出后将不会保留。',
  }))) return
  done()
}

function resetSourceDrawer() {
  clearTimeout(sourceSearchTimer)
  sourceRequestSequence += 1
  sourceProducts.value = []
  sourceTotal.value = 0
  sourceKeyword.value = ''
  sourceError.value = ''
  sourceCategoryError.value = ''
  sourceResultMessage.value = ''
  sourceSelectedProducts.value = new Map()
  sourceTopCategoryId.value = null
  sourceSecondCategoryId.value = null
  sourceThirdCategoryId.value = null
  sourceFourthCategoryId.value = null
  sourceSubmitCurrent.value = 0
  sourceSubmitTotal.value = 0
  sourcePagination.page = 1
}

function isSourceSelected(item) {
  return sourceSelectedProducts.value.has(Number(item?.product_archive_id || 0))
}

function toggleSourceProduct(item) {
  const archiveId = Number(item?.product_archive_id || 0)
  if (!archiveId || item?.already_imported || sourceSubmitting.value) return
  const next = new Map(sourceSelectedProducts.value)
  if (next.has(archiveId)) next.delete(archiveId)
  else next.set(archiveId, item)
  sourceSelectedProducts.value = next
}

async function refreshSourceOptions() {
  await Promise.all([loadSourceCatalogs(), loadSourceOptions()])
}

function selectSourceTopCategory(value) {
  sourceTopCategoryId.value = value || null
  sourceSecondCategoryId.value = null
  sourceThirdCategoryId.value = null
  sourceFourthCategoryId.value = null
  sourcePagination.page = 1
  loadSourceOptions()
}

function selectSourceSecondCategory(value) {
  sourceSecondCategoryId.value = value || null
  sourceThirdCategoryId.value = null
  sourceFourthCategoryId.value = null
  sourcePagination.page = 1
  loadSourceOptions()
}

function selectSourceThirdCategory(value) {
  sourceFourthCategoryId.value = null
  sourceThirdCategoryId.value = value || null
  sourcePagination.page = 1
  loadSourceOptions()
}

function selectSourceFourthCategory(value) {
  sourceFourthCategoryId.value = value || null
  sourcePagination.page = 1
  loadSourceOptions()
}

function resetSourceFilters() {
  clearTimeout(sourceSearchTimer)
  sourceKeyword.value = ''
  sourceTopCategoryId.value = null
  sourceSecondCategoryId.value = null
  sourceThirdCategoryId.value = null
  sourceFourthCategoryId.value = null
  sourcePagination.page = 1
  loadSourceOptions()
}

async function confirmSourceSelection() {
  const selected = sourceSelectedList.value
  if (!selected.length || sourceSubmitting.value) return
  sourceSubmitting.value = true
  sourceSubmitCurrent.value = 0
  sourceSubmitTotal.value = selected.length
  sourceError.value = ''
  sourceResultMessage.value = ''
  const remaining = new Map(sourceSelectedProducts.value)
  const failedNames = []
  let successCount = 0
  try {
    for (const [index, item] of selected.entries()) {
      sourceSubmitCurrent.value = index + 1
      const archiveId = Number(item?.product_archive_id || 0)
      try {
        await api.post(productConfig.value.endpoint, { product_archive_id: archiveId })
        remaining.delete(archiveId)
        successCount += 1
      } catch {
        failedNames.push(item?.name || `产品档案 #${archiveId}`)
      }
    }
    sourceSelectedProducts.value = remaining
    await Promise.all([loadProducts(), loadSourceOptions()])
    if (successCount) {
      sourceResultMessage.value = `已成功录入 ${successCount} 项定制商品，可继续选择其他产品。`
      ElMessage.success(`已录入 ${successCount} 项定制商品`)
    }
    if (failedNames.length) {
      sourceError.value = `${failedNames.join('、')}录入失败，请重试。`
    }
  } finally {
    sourceSubmitting.value = false
    sourceSubmitCurrent.value = 0
    sourceSubmitTotal.value = 0
  }
}

async function openImportedProduct(item) {
  if (!item?.imported_product_id) return
  if (sourceSelectedList.value.length && !(await confirmDiscardChanges({
    message: '当前选择的产品尚未录入，进入编辑后将不会保留。',
  }))) return
  sourceSelectedProducts.value = new Map()
  sourceDrawerVisible.value = false
  router.push(`${productConfig.value.editPath}/${item.imported_product_id}`)
}

async function changeStatus(item, nextStatus) {
  updatingId.value = item.id
  try {
    await api.put(`${productConfig.value.endpoint}/${item.id}`, { status: nextStatus })
    ElMessage.success(nextStatus === 'active' ? '商品已上架' : '商品已下架')
    await loadProducts()
  } finally { updatingId.value = null }
}

async function removeProduct(item) {
  try { await ElMessageBox.confirm(`确定删除${productConfig.value.label}「${item.name}」吗？`, `删除${productConfig.value.label}`, { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' }) } catch { return }
  await api.delete(`${productConfig.value.endpoint}/${item.id}`)
  ElMessage.success(`${productConfig.value.label}已删除`)
  await loadProducts()
}

watch(keyword, scheduleSearch)
watch(sourceKeyword, () => {
  if (!sourceDrawerVisible.value) return
  clearTimeout(sourceSearchTimer)
  sourceSearchTimer = setTimeout(() => {
    sourcePagination.page = 1
    loadSourceOptions()
  }, 280)
})
watch(() => productConfig.value.endpoint, () => {
  clearTimeout(searchTimer)
  sourceDrawerVisible.value = false
  pagination.page = 1
  keyword.value = ''
  loadProducts()
})
onMounted(loadProducts)
onBeforeUnmount(() => {
  clearTimeout(searchTimer)
  clearTimeout(sourceSearchTimer)
})
</script>

<style scoped>
.discount-page { min-height: 100%; color: #111827; --border: #e2e8f0; --muted: #64748b; --accent: #2563eb; }
.page-head { display: flex; min-height: 82px; align-items: center; justify-content: space-between; gap: 18px; margin-bottom: 12px; border: 1px solid var(--border); border-radius: 8px; background: #fff; padding: 14px 18px; }
.eyebrow { color: var(--accent); font-size: 12px; font-weight: 700; }.page-head h1 { display: flex; align-items: center; gap: 8px; margin: 4px 0 0; font-size: 20px; }.page-head p { margin: 5px 0 0; color: var(--muted); font-size: 13px; }.head-actions { display: flex; gap: 8px; }
.list-panel { overflow: hidden; border: 1px solid var(--border); border-radius: 8px; background: #fff; }.panel-head { display: flex; align-items: center; justify-content: space-between; gap: 14px; min-height: 60px; border-bottom: 1px solid var(--border); padding: 10px 14px; }.panel-head > div:first-child { display: flex; align-items: baseline; gap: 9px; }.panel-head strong { font-size: 15px; }.panel-head span { color: var(--muted); font-size: 12px; }.list-filters, .source-toolbar { display: flex; align-items: center; gap: 8px; }.search-field { display: flex; height: 34px; min-width: 260px; align-items: center; gap: 7px; border: 1px solid #cbd5e1; border-radius: 6px; padding: 0 9px; color: #94a3b8; }.search-field:focus-within { border-color: var(--accent); }.search-field input { min-width: 0; flex: 1; border: 0; outline: 0; color: #334155; }.search-field button { display: grid; width: 20px; height: 20px; place-items: center; border: 0; background: transparent; color: #94a3b8; cursor: pointer; }
.table-scroll { overflow: auto; }.product-table { width: 100%; min-width: 1040px; border-collapse: collapse; font-size: 12px; }.product-table th { height: 42px; background: #f8fafc; color: #64748b; font-weight: 700; text-align: center; }.product-table th, .product-table td { border-bottom: 1px solid #eef2f7; padding: 9px 12px; }.product-table tr:hover td { background: #f8fbff; }.product-cell { display: flex; min-width: 240px; align-items: center; gap: 9px; }.product-cell > div:last-child { min-width: 0; }.product-cell strong, .product-cell span { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.product-cell span, .sub-value, .date-cell { margin-top: 4px; color: var(--muted); font-size: 11px; }.thumb, .source-thumb { display: grid; width: 40px; height: 40px; flex: 0 0 auto; place-items: center; overflow: hidden; border-radius: 6px; background: #eef2f7; color: #94a3b8; }.thumb :deep(.el-image), .source-thumb :deep(.el-image) { width: 100%; height: 100%; }.category-path { display: block; max-width: 230px; overflow: hidden; color: #475569; text-overflow: ellipsis; white-space: nowrap; }.price-value { display: block; color: #be123c; font-variant-numeric: tabular-nums; }.source-badge, .status-badge { display: inline-flex; align-items: center; border-radius: 999px; background: #f1f5f9; padding: 4px 8px; color: #64748b; font-size: 11px; font-weight: 700; white-space: nowrap; }.source-badge.imported { background: #eff6ff; color: #2563eb; }.status-badge i { width: 6px; height: 6px; margin-right: 5px; border-radius: 50%; background: currentColor; }.status-badge.is-active { background: #ecfdf5; color: #047857; }.status-badge.is-draft { background: #fffbeb; color: #b45309; }.status-badge.is-inactive { background: #f1f5f9; color: #64748b; }.row-actions { display: flex; align-items: center; gap: 2px; white-space: nowrap; }.row-actions :deep(.el-button) { padding: 3px 5px; }.empty-cell { height: 180px; color: #94a3b8; text-align: center; }.pagination-wrapper { display: flex; justify-content: flex-end; border-top: 1px solid var(--border); padding: 10px 14px; }
:global(.custom-product-import-drawer) { --source-accent: #2563eb; --source-accent-soft: #eff6ff; overflow: hidden; border-left: 1px solid #dbe4f0; box-shadow: -28px 0 64px rgba(15, 23, 42, .22); }
:global(.custom-product-import-drawer .el-drawer__header) { min-height: 76px; flex-shrink: 0; margin: 0; border-bottom: 1px solid #e2e8f0; padding: 14px 18px; }
:global(.custom-product-import-drawer .el-drawer__close-btn) { width: 36px; height: 36px; border-radius: 8px; }
:global(.custom-product-import-drawer .el-drawer__close-btn:hover) { color: #2563eb; background: #eff6ff; }
:global(.custom-product-import-drawer .el-drawer__body) { min-height: 0; overflow-y: auto; padding: 0 18px; background: #fff; }
:global(.custom-product-import-drawer .el-drawer__footer) { flex-shrink: 0; border-top: 1px solid #dbe4f0; padding: 0; background: #fff; }
:global(.custom-product-import-mask) { background: rgba(15, 23, 42, .34); }
.source-drawer-heading { display: grid; width: 100%; grid-template-columns: 42px minmax(0, 1fr); align-items: center; gap: 12px; padding-right: 10px; }
.source-drawer-icon { display: grid; width: 42px; height: 42px; place-items: center; border-radius: 8px; color: #1d4ed8; background: #eff6ff; }
.source-drawer-heading > div { min-width: 0; }.source-drawer-heading small { display: block; color: #64748b; font-size: 11px; }.source-drawer-heading h2 { margin: 2px 0 3px; color: #172033; font-size: 17px; line-height: 1.3; }.source-drawer-heading p { margin: 0; overflow: hidden; color: #64748b; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.source-drawer-shell { min-height: 100%; padding: 14px 2px 22px; }
.source-picker-toolbar { position: sticky; top: 0; z-index: 3; display: grid; grid-template-columns: minmax(250px, .85fr) minmax(420px, 1.4fr) 36px; align-items: end; gap: 12px; margin-bottom: 14px; border: 1px solid #e2e8f0; border-radius: 8px; background: rgba(248, 250, 252, .97); padding: 11px 12px; box-shadow: 0 4px 12px rgba(15, 23, 42, .035); backdrop-filter: blur(8px); }
.source-toolbar-field { display: grid; min-width: 0; gap: 6px; }.source-toolbar-label { color: #475569; font-size: 11px; font-weight: 600; }.source-search-field { min-width: 0; }.source-catalog-picker { display: grid; min-width: 0; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }.source-refresh-button { width: 36px; height: 32px; padding: 0; }
.source-result-message, .source-error { display: flex; min-height: 36px; align-items: center; justify-content: space-between; gap: 12px; margin: 0 0 10px; border-radius: 6px; padding: 8px 10px; font-size: 12px; }.source-result-message { border: 1px solid #bbf7d0; background: #f0fdf4; color: #047857; }.source-error { border: 1px solid #fecaca; background: #fef2f2; color: #b91c1c; }.source-category-error { margin: -2px 0 10px; color: #b45309; font-size: 12px; }
.source-product-grid { display: grid; min-height: 320px; grid-template-columns: repeat(2, minmax(0, 1fr)); grid-auto-rows: minmax(158px, auto); align-content: start; gap: 12px; }
.source-product-card { position: relative; display: grid; min-height: 158px; overflow: hidden; grid-template-columns: 124px minmax(0, 1fr); border: 1px solid #e2e8f0; border-radius: 8px; background: #fff; transition: border-color 180ms ease, box-shadow 180ms ease, transform 180ms ease; }
.source-product-card:hover { border-color: #bfdbfe; box-shadow: 0 10px 24px rgba(37, 99, 235, .09); transform: translateY(-2px); }.source-product-card.selected { border-color: #2563eb; background: #f8fbff; box-shadow: 0 0 0 2px rgba(37, 99, 235, .1); }.source-product-card.imported { background: #fbfdff; }
.source-card-hit-area { position: absolute; z-index: 1; inset: 0; border: 0; border-radius: 8px; background: transparent; cursor: pointer; }.source-card-hit-area:focus-visible { outline: 2px solid #2563eb; outline-offset: -3px; }.source-card-hit-area:disabled { cursor: wait; }
.source-card-image { overflow: hidden; border-right: 1px solid #eef2f7; background: #f8fafc; }.source-card-image :deep(.el-image), .source-image-placeholder { width: 100%; height: 100%; }.source-card-image :deep(.el-image) { box-sizing: border-box; padding: 8px; }.source-image-placeholder { display: grid; place-items: center; color: #94a3b8; }
.source-card-copy { display: flex; min-width: 0; flex-direction: column; padding: 13px 14px; }.source-card-context { display: flex; min-width: 0; align-items: center; justify-content: space-between; gap: 8px; color: #64748b; font-size: 11px; }.source-card-context span { min-width: 0; flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.source-card-context em { flex: 0 0 auto; border-radius: 4px; padding: 2px 6px; background: #f1f5f9; color: #64748b; font-style: normal; }.source-card-context em.is-active { color: #047857; background: #ecfdf5; }.source-card-context em.is-draft { color: #b45309; background: #fffbeb; }
.source-card-copy h3 { display: -webkit-box; min-height: 40px; margin: 7px 0 3px; overflow: hidden; color: #172033; font-size: 14px; font-weight: 600; line-height: 1.45; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }.source-card-copy > p { margin: 0 0 10px; overflow: hidden; color: #64748b; font-size: 12px; line-height: 1.5; text-overflow: ellipsis; white-space: nowrap; }
.source-card-footer { display: flex; align-items: end; justify-content: space-between; gap: 10px; margin-top: auto; }.source-card-footer small, .source-card-footer strong { display: block; }.source-card-footer small { color: #94a3b8; font-size: 10px; }.source-card-footer strong { margin-top: 2px; color: #dc2626; font-size: 15px; font-variant-numeric: tabular-nums; }.source-card-actions { position: relative; z-index: 2; display: flex; align-items: center; gap: 6px; }.source-card-actions :deep(.el-button) { min-width: 76px; margin: 0; padding-inline: 9px; }.source-card-actions .source-badge { min-width: auto; }
.source-picker-empty { grid-column: 1 / -1; display: grid; min-height: 320px; place-items: center; }.source-pagination { display: flex; min-height: 54px; align-items: center; justify-content: space-between; gap: 12px; padding: 14px 2px 0; color: #64748b; font-size: 12px; }
.source-confirm-bar { display: flex; min-height: 64px; align-items: center; justify-content: space-between; gap: 16px; padding: 10px 20px; }.source-confirm-bar > span { color: #475569; font-size: 13px; }.source-confirm-bar > span strong { color: #1d4ed8; font-size: 18px; }.source-confirm-bar :deep(.el-button) { min-width: 188px; }
@media (max-width: 980px) { .source-picker-toolbar { grid-template-columns: minmax(0, 1fr) 36px; }.source-catalog-field { grid-column: 1 / -1; grid-row: 2; }.source-product-grid { grid-template-columns: 1fr; } }
@media (max-width: 760px) { .page-head, .panel-head { align-items: flex-start; flex-direction: column; }.head-actions, .list-filters { width: 100%; }.head-actions :deep(.el-button) { min-width: 0; flex: 1; }.search-field { min-width: 0; flex: 1; }:global(.custom-product-import-drawer) { width: 100vw !important; }.source-drawer-heading p { white-space: normal; }.source-picker-toolbar { grid-template-columns: minmax(0, 1fr) 40px; }.source-catalog-picker { grid-template-columns: 1fr; }.source-product-card { grid-template-columns: 104px minmax(0, 1fr); }.source-card-footer { align-items: flex-start; flex-direction: column; }.source-card-actions { align-self: stretch; }.source-card-actions :deep(.el-button) { min-height: 40px; flex: 1; }.source-confirm-bar { align-items: stretch; flex-direction: column; }.source-confirm-bar :deep(.el-button) { width: 100%; min-height: 40px; } }
</style>
