<script setup>
import { categoryDisplayName, hideCableSeries, storefrontCategoryTree, useDesktopCategoryControls } from '../../utils/categoryDesktop'
import { computed, onBeforeUnmount, reactive, ref, shallowRef, watch } from 'vue'
import { Box, PictureFilled, Plus, Refresh, Search, SetUp } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { MessageSquareText, SlidersHorizontal } from 'lucide-vue-next'
import api from '../../api'
import { archiveMeasurementSnapshot as buildArchiveMeasurementSnapshot, loadProductArchiveGallery } from '../../utils/productArchiveGallery'
import { mallProductFeedbackSourceId } from '../../utils/productFeedback'
import { useProductFeedbackSummaries } from '../../utils/productFeedbackSummaries'
import MallPricePreferenceDrawer from '../MallPricePreferenceDrawer.vue'
import {
  moveLecternAccessoryCategoryLast,
} from '../../utils/mallAccessoryProducts'
import ProductFeedbackRecordsDialog from '../ProductFeedbackRecordsDialog.vue'
import QuoteCustomizationDialog from './QuoteCustomizationDialog.vue'
import ScreenVariantList from '../ScreenVariantList.vue'
import { isLecternDisplayProduct } from '../../utils/screenVariants'
import { commodityDisplayPrice } from '../../utils/priceDisplay'
import { loadBrandSeriesListing } from '../../utils/brandSeries'
import BrandSeriesPicker from '../BrandSeriesPicker.vue'

const desktopCategories = useDesktopCategoryControls()

const props = defineProps({
  active: { type: Boolean, default: false },
  roomName: { type: String, default: '' },
  solutionName: { type: String, default: '' },
  productBusiness: { type: Boolean, default: false },
  hideFooter: { type: Boolean, default: false },
  sessionKey: { type: Number, default: 0 },
  initialKeyword: { type: String, default: '' },
})

const emit = defineEmits(['confirm', 'open-detail', 'open-options', 'selection-change'])

const loading = shallowRef(false)
const keyword = shallowRef('')
const topCategoryId = shallowRef(null)
const secondCategoryId = shallowRef(null)
const thirdCategoryId = shallowRef(null)
const fourthCategoryId = shallowRef(null)
const products = ref([])
const activeBrandSeries = shallowRef(null)
const brandSeriesPickerRef = ref(null)
const {
  openCountFor: productFeedbackOpenCount,
  setOpenCount: setProductFeedbackOpenCount,
} = useProductFeedbackSummaries(products, { enabled: () => props.active })
const archiveCatalogs = ref([])
const catalogs = computed(() => desktopCategories.value ? storefrontCategoryTree(archiveCatalogs.value) : archiveCatalogs.value)
const total = shallowRef(0)
const pagination = reactive({ page: 1, pageSize: 24 })
const selectedProducts = ref(new Map())
const customizationVisible = ref(false)
const customizationProduct = ref(null)
const productCustomizations = ref(new Map())
const productFeedbackRecordsVisible = ref(false)
const productFeedbackRecordsProduct = ref(null)
const productFeedbackInitialTab = ref('create')
const pricePreferenceVisible = ref(false)
const activePriceLabel = ref('媒体价格')
let pricePreferenceExpiryTimer = null
const selectedList = computed(() => [...selectedProducts.value.values()])
const selectionsBySource = computed(() => {
  const grouped = new Map()
  for (const selection of selectedList.value) {
    const sourceId = Number(selection._solution_picker_source_id)
    if (!grouped.has(sourceId)) grouped.set(sourceId, [])
    grouped.get(sourceId).push(selection)
  }
  return grouped
})
let selectionSequence = 0
let keywordSearchTimer = null
let productSyncTimer = null
let productsRequestSequence = 0
let refreshCatalogOnNextLoad = true
const PRODUCT_SYNC_POLL_DELAYS = [700, 1400, 2500, 4500, 8000, 12000, 18000]
const DISCOUNT_CATEGORY_ID = 'discount-products'
const CUSTOM_CATEGORY_ID = 'custom-products'
const discountCategory = Object.freeze({ id: DISCOUNT_CATEGORY_ID, name: '折扣商品', children: [] })
const customCategory = Object.freeze({ id: CUSTOM_CATEGORY_ID, name: '定制商品', children: [] })

const topCategories = computed(() => [...catalogs.value, discountCategory, customCategory])
const isSpecialCategory = computed(() => [DISCOUNT_CATEGORY_ID, CUSTOM_CATEGORY_ID].includes(topCategoryId.value))
const secondCategories = computed(() => (
  topCategories.value.find(item => Number(item.id) === Number(topCategoryId.value))?.children || []
))
const hideThirdCategoryLevel = computed(() => {
  const category = topCategories.value.find(item => String(item.id) === String(topCategoryId.value))
  return hideCableSeries(category, desktopCategories.value)
})
const thirdCategories = computed(() => (
  hideThirdCategoryLevel.value
    ? []
    : secondCategories.value.find(item => Number(item.id) === Number(secondCategoryId.value))?.children || []
))
const fourthCategories = computed(() => thirdCategories.value.find(item => Number(item.id) === Number(thirdCategoryId.value))?.children || [])
const selectedCategoryId = computed(() => fourthCategoryId.value || thirdCategoryId.value || secondCategoryId.value || topCategoryId.value || null)
const isSelfMadeCategory = computed(() => {
  if (isSpecialCategory.value) return false
  const category = catalogs.value.find(item => String(item.id) === String(topCategoryId.value))
  return String(category?.name || '').trim() === '自制设备'
})

function productCategoryLabel(product) {
  if (product.is_discount) return '折扣商品'
  if (product.is_custom_product) return '定制商品'
  return desktopCategories.value ? categoryDisplayName(product.category_name, product.category_path) : product.category_name || '未分类'
}

function selectDefaultTopCategory() {
  if (topCategoryId.value || keyword.value.trim() || !catalogs.value.length) return
  const category = catalogs.value.find(item => String(item.name || '').trim() === '自制设备')
  if (category) topCategoryId.value = category.id
}

async function loadCatalogs(force = false) {
  if (force || !catalogs.value.length) {
    const res = await api.get('/categories', { params: { local_only: 'true' } })
    archiveCatalogs.value = moveLecternAccessoryCategoryLast(res.data || [])
  }
  selectDefaultTopCategory()
}

async function loadPricePreference() {
  const response = await api.get('/mall-price-preference', { params: { summary: 1 } })
  activePriceLabel.value = response.data?.price_label || '媒体价格'
  schedulePricePreferenceExpiry(response.data)
}

async function handlePricePreferenceSaved(preference) {
  activePriceLabel.value = preference?.price_label || '媒体价格'
  schedulePricePreferenceExpiry(preference)
  await search()
}

function schedulePricePreferenceExpiry(preference = {}) {
  if (pricePreferenceExpiryTimer) window.clearTimeout(pricePreferenceExpiryTimer)
  pricePreferenceExpiryTimer = null
  const expiresAt = Date.parse(preference.display_expires_at || '')
  if (!Number.isFinite(expiresAt)) return
  pricePreferenceExpiryTimer = window.setTimeout(async () => {
    pricePreferenceExpiryTimer = null
    await loadPricePreference()
    await search()
    ElMessage.info('价格显示时间已结束，已恢复为媒体价格')
  }, Math.max(expiresAt - Date.now() + 250, 0))
}

function cancelProductSyncPolling() {
  if (productSyncTimer === null) return
  window.clearTimeout(productSyncTimer)
  productSyncTimer = null
}

async function loadProducts({ syncAttempt = 0 } = {}) {
  cancelProductSyncPolling()
  const requestSequence = ++productsRequestSequence
  if (syncAttempt === 0 || !products.value.length) loading.value = true
  try {
    const params = {
      status: 'active',
      mall_visible: true,
      page: pagination.page,
      page_size: pagination.pageSize,
      view: 'summary',
    }
    if (topCategoryId.value === DISCOUNT_CATEGORY_ID) params.discount = '1'
    if (topCategoryId.value === CUSTOM_CATEGORY_ID) params.custom = '1'
    if (isSelfMadeCategory.value) params.commodity_only = '1'
    if (keyword.value.trim()) params.keyword = keyword.value.trim()
    if (!isSpecialCategory.value && selectedCategoryId.value) params.category_id = selectedCategoryId.value
    if (refreshCatalogOnNextLoad && !isSpecialCategory.value) {
      params.refresh_catalog = '1'
      refreshCatalogOnNextLoad = false
    }
    const res = await loadBrandSeriesListing(api, params, { enabled: desktopCategories.value, categories: archiveCatalogs.value, isCurrent: () => props.active && requestSequence === productsRequestSequence })
    if (requestSequence !== productsRequestSequence) return
    products.value = res.data.items || []
    total.value = Number(res.data.total || 0)
    if (res.data.syncing && syncAttempt < PRODUCT_SYNC_POLL_DELAYS.length) {
      const delay = PRODUCT_SYNC_POLL_DELAYS[syncAttempt]
      productSyncTimer = window.setTimeout(() => {
        productSyncTimer = null
        if (props.active && requestSequence === productsRequestSequence) {
          loadProducts({ syncAttempt: syncAttempt + 1 })
        }
      }, delay)
    } else if (syncAttempt > 0 && !res.data.syncing) {
      await loadCatalogs(true)
    }
  } finally {
    if (requestSequence === productsRequestSequence) loading.value = false
  }
}

function refreshProducts() {
  refreshCatalogOnNextLoad = true
  return loadProducts()
}

function search() {
  cancelScheduledSearch()
  pagination.page = 1
  return loadProducts()
}

function cancelScheduledSearch() {
  if (keywordSearchTimer === null) return
  clearTimeout(keywordSearchTimer)
  keywordSearchTimer = null
}

function scheduleKeywordSearch() {
  cancelScheduledSearch()
  keywordSearchTimer = setTimeout(() => {
    keywordSearchTimer = null
    if (props.active) search()
  }, 180)
}

function resetAndLoad() {
  cancelProductSyncPolling()
  refreshCatalogOnNextLoad = true
  keyword.value = String(props.initialKeyword || '').trim()
  topCategoryId.value = null
  secondCategoryId.value = null
  thirdCategoryId.value = null
  fourthCategoryId.value = null
  pagination.page = 1
  selectedProducts.value = new Map()
  selectionSequence = 0
  productCustomizations.value = new Map()
  customizationVisible.value = false
  customizationProduct.value = null
  if (props.active) loadCatalogs().then(() => loadProducts())
}

function selectTopCategory(value) {
  topCategoryId.value = value || null
  secondCategoryId.value = null
  thirdCategoryId.value = null
  fourthCategoryId.value = null
  search()
}

function selectSecondCategory(value) {
  secondCategoryId.value = value || null
  thirdCategoryId.value = null
  fourthCategoryId.value = null
  search()
}

function selectThirdCategory(value) {
  fourthCategoryId.value = null
  thirdCategoryId.value = value || null
  search()
}

function selectFourthCategory(value) {
  fourthCategoryId.value = value || null
  search()
}

function isSelected(product) {
  return selectionsForProduct(product).length > 0
}

function selectionsForProduct(product) {
  if (product?.is_brand_series) return selectedList.value.filter(row => row._solution_option_config?.snapshot?.brand_series?.key === product.id)
  return selectionsBySource.value.get(Number(product?.id)) || []
}

function selectedProduct(product) {
  return selectedProducts.value.get(product?._solution_picker_key) || null
}

function customizationKey(product) {
  return product?._solution_picker_key || `source:${product?._solution_picker_source_id || product?.id}`
}

function customizationFor(product) {
  return productCustomizations.value.get(customizationKey(product)) || product?.quote_customization || null
}

function isCustomized(product) {
  return Boolean(customizationFor(product)?.enabled)
}

function openProductFeedback(product) {
  if (!mallProductFeedbackSourceId(product)) return
  productFeedbackRecordsProduct.value = product
  productFeedbackInitialTab.value = 'create'
  productFeedbackRecordsVisible.value = true
}

function openProductFeedbackRecords(product) {
  productFeedbackRecordsProduct.value = product
  productFeedbackInitialTab.value = 'open'
  productFeedbackRecordsVisible.value = true
}

function productWithCustomization(product) {
  const customization = customizationFor(product)
  return customization?.enabled ? { ...product, quote_customization: { ...customization } } : { ...product }
}

function openProductDetail(product) {
  if (product.is_brand_series) { activeBrandSeries.value = product; return }
  emit('open-detail', product)
}

function confirmBrandSeries(rows) {
  const seriesKey = activeBrandSeries.value?.id
  selectedProducts.value = new Map([...selectedProducts.value].filter(([, row]) => row._solution_option_config?.snapshot?.brand_series?.key !== seriesKey))
  for (const row of rows) setConfiguredSelection(row.product, row)
  emit('selection-change', selectedList.value)
  activeBrandSeries.value = null
}

function toggleProduct(product) {
  if (product.is_brand_series) { activeBrandSeries.value = product; return }
  emit('open-options', productWithCustomization(product))
}

function selectScreenVariant(card, member) {
  emit('open-options', {
    ...productWithCustomization(card),
    ...member,
    _solution_picker_source_id: card.id,
  })
}

function removeSelection(product) {
  const next = new Map(selectedProducts.value)
  next.delete(product._solution_picker_key)
  selectedProducts.value = next
  const customizations = new Map(productCustomizations.value)
  customizations.delete(customizationKey(product))
  productCustomizations.value = customizations
  emit('selection-change', selectedList.value)
}

function setConfiguredSelection(sourceProduct, selection) {
  const sourceKey = Number(sourceProduct?._solution_picker_source_id || sourceProduct?.id)
  const configuredProduct = selection?.product && typeof selection.product === 'object'
    ? selection.product
    : sourceProduct
  if (!sourceKey || !configuredProduct) return
  const customization = customizationFor(sourceProduct) || configuredProduct?.quote_customization
  // The card identifies a commodity; each configured product needs its own
  // selection key. Only an explicit edit reuses an existing selection key.
  const selectionKey = sourceProduct?._solution_picker_key || `selection:${++selectionSequence}`
  const next = new Map(selectedProducts.value)
  next.set(selectionKey, {
    ...configuredProduct,
    ...(customization?.enabled ? { quote_customization: { ...customization } } : {}),
    _solution_picker_key: selectionKey,
    _solution_picker_source_id: sourceKey,
    _solution_option_config: {
      quantity: Number(selection?.quantity) > 0 ? Number(selection.quantity) : 1,
      unitPrice: selection?.unitPrice,
      snapshot: selection?.snapshot && typeof selection.snapshot === 'object'
        ? { ...selection.snapshot }
        : {},
    },
  })
  selectedProducts.value = next
  if (!sourceProduct?._solution_picker_key) {
    const customizations = new Map(productCustomizations.value)
    customizations.delete(customizationKey(sourceProduct))
    productCustomizations.value = customizations
  }
  emit('selection-change', selectedList.value)
}

async function addFirstProduct() {
  cancelScheduledSearch()
  await search()
  const firstProduct = products.value[0]
  if (!firstProduct) return
  toggleProduct(firstProduct)
}

function openCustomization(product) {
  customizationProduct.value = product
  customizationVisible.value = true
}

function saveCustomization(value) {
  const product = customizationProduct.value
  if (!product) return
  const customizations = new Map(productCustomizations.value)
  customizations.set(customizationKey(product), { ...value })
  productCustomizations.value = customizations
  const selected = new Map(selectedProducts.value)
  const selectionKey = product._solution_picker_key
  if (selected.has(selectionKey)) {
    selected.set(selectionKey, {
      ...selected.get(selectionKey),
      quote_customization: { ...value },
    })
    selectedProducts.value = selected
    emit('selection-change', selectedList.value)
  } else {
    emit('open-options', productWithCustomization(product))
  }
  customizationVisible.value = false
}

function clearCustomization() {
  const product = customizationProduct.value
  if (!product) return
  const customizations = new Map(productCustomizations.value)
  customizations.delete(customizationKey(product))
  productCustomizations.value = customizations
  const selected = new Map(selectedProducts.value)
  const selectionKey = product._solution_picker_key
  if (selected.has(selectionKey)) {
    const row = { ...selected.get(selectionKey) }
    delete row.quote_customization
    row._solution_option_config = {
      ...row._solution_option_config,
      snapshot: { ...row._solution_option_config?.snapshot },
    }
    delete row._solution_option_config.snapshot.quote_customization
    selected.set(selectionKey, row)
  }
  selectedProducts.value = selected
  emit('selection-change', selectedList.value)
}

async function confirmSelection() {
  if (!selectedList.value.length) return
  loading.value = true
  try {
    const enriched = await Promise.all(selectedList.value.map(async product => {
      if (!product?.product_archive_id) return product
      try {
        const gallery = await loadProductArchiveGallery(product.product_archive_id)
        return { ...product, ...buildArchiveMeasurementSnapshot(gallery.archiveProduct) }
      } catch {
        return product
      }
    }))
    emit('confirm', enriched)
  } finally {
    loading.value = false
  }
}

async function canClose() {
  if (brandSeriesPickerRef.value && !await brandSeriesPickerRef.value.canClose()) return false
  activeBrandSeries.value = null
  return true
}
defineExpose({ setConfiguredSelection, selectedProduct, canClose })

function formatPrice(value) {
  return Number(value || 0).toLocaleString('zh-CN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })
}

watch(
  () => props.active,
  (isActive, wasActive) => {
    if (isActive) {
      if (wasActive === false) refreshCatalogOnNextLoad = true
      Promise.all([loadCatalogs(), loadPricePreference()]).then(() => loadProducts())
    } else {
      cancelProductSyncPolling()
      productsRequestSequence += 1
    }
  },
  { immediate: true },
)

watch(() => props.sessionKey, () => {
  activeBrandSeries.value = null
  resetAndLoad()
  emit('selection-change', [])
})

watch(desktopCategories, () => { if (props.active) search() })

onBeforeUnmount(() => {
  cancelScheduledSearch()
  cancelProductSyncPolling()
  if (pricePreferenceExpiryTimer) window.clearTimeout(pricePreferenceExpiryTimer)
})
</script>

<template>
  <div class="solution-mall-picker-panel">
    <div class="picker-shell">
      <div class="picker-toolbar">
        <div class="toolbar-field toolbar-search">
          <span class="toolbar-label">搜索商品</span>
          <el-input
            v-model="keyword"
            clearable
            placeholder="输入商品名称、型号或品牌"
            @input="scheduleKeywordSearch"
            @keyup.enter="addFirstProduct"
            @clear="search"
          >
            <template #prefix><el-icon><Search /></el-icon></template>
          </el-input>
        </div>
        <div class="toolbar-field toolbar-catalog">
          <span class="toolbar-label">商城分类</span>
          <div class="catalog-picker">
            <el-select :model-value="topCategoryId" clearable filterable placeholder="一级分类" @change="selectTopCategory">
              <el-option v-for="item in topCategories" :key="item.id" :label="item.name" :value="item.id" />
            </el-select>
            <el-select :model-value="secondCategoryId" clearable filterable placeholder="二级分类" :disabled="!topCategoryId || isSpecialCategory" @change="selectSecondCategory">
              <el-option v-for="item in secondCategories" :key="item.id" :label="item.name" :value="item.id" />
            </el-select>
            <el-select v-if="!hideThirdCategoryLevel" :model-value="thirdCategoryId" clearable filterable placeholder="三级分类" :disabled="!secondCategoryId" @change="selectThirdCategory">
              <el-option v-for="item in thirdCategories" :key="item.id" :label="item.name" :value="item.id" />
            </el-select>
            <el-select v-if="desktopCategories && fourthCategories.length" :model-value="fourthCategoryId" clearable filterable placeholder="子分类" :disabled="!thirdCategoryId" @change="selectFourthCategory">
              <el-option v-for="item in fourthCategories" :key="item.id" :label="item.name" :value="item.id" />
            </el-select>
          </div>
        </div>
        <el-tooltip content="刷新商品">
          <el-button class="refresh-button" plain aria-label="刷新商品" @click="refreshProducts">
            <el-icon><Refresh /></el-icon>
          </el-button>
        </el-tooltip>
        <el-button
          class="price-setting-button"
          plain
          aria-haspopup="dialog"
          data-ai-action="mall.price-preference.open"
          @click="pricePreferenceVisible = true"
        >
          <SlidersHorizontal :size="15" aria-hidden="true" />
          {{ activePriceLabel }}
        </el-button>
      </div>

      <div class="product-grid" v-loading="loading">
        <article
          v-for="product in products"
          :key="product.id"
          class="product-card"
          :class="{ selected: isSelected(product), 'has-screen-variants': isLecternDisplayProduct(product) }"
          @click="toggleProduct(product)"
        >
          <div
            class="product-image"
            role="button"
            tabindex="0"
            title="查看商品详情"
            @click.stop="openProductDetail(product)"
            @keydown.enter.stop="openProductDetail(product)"
          >
            <el-image v-if="product.image_url" :src="product.image_url" fit="contain">
              <template #error><div class="image-placeholder"><el-icon><PictureFilled /></el-icon></div></template>
            </el-image>
            <div v-else class="image-placeholder"><el-icon><PictureFilled /></el-icon></div>
          </div>
          <div class="product-copy">
            <div class="product-context">
              <span>{{ productCategoryLabel(product) }}</span>
              <div class="product-context-actions">
                <div v-if="!product.is_brand_series" class="product-feedback-control">
                  <button
                    type="button"
                    class="product-feedback-button"
                    data-ai-action="mall.product.feedback.open"
                    title="我要提议"
                    :aria-label="`提议商品：${product.name || product.full_name || '未命名商品'}`"
                    @click.stop="openProductFeedback(product)"
                  >
                    <MessageSquareText aria-hidden="true" />
                    <span>我要提议</span>
                  </button>
                  <button
                    v-if="productFeedbackOpenCount(product)"
                    type="button"
                    class="product-feedback-count"
                    :title="`查看 ${productFeedbackOpenCount(product)} 个待接受或正在处理的提议`"
                    :aria-label="`查看商品“${product.name || product.full_name || '未命名商品'}”的 ${productFeedbackOpenCount(product)} 个待接受或正在处理的提议`"
                    @click.stop="openProductFeedbackRecords(product)"
                  >{{ productFeedbackOpenCount(product) }}</button>
                </div>
                <em>{{ product.is_discount ? '折扣商品' : product.is_custom_product ? '定制商品' : '正式商品' }}</em>
              </div>
            </div>
            <h3 :title="product.name">{{ product.name }}</h3>
            <p class="product-meta" :class="{ 'screen-aggregate-meta': isLecternDisplayProduct(product) }" :title="[product.brand, product.model].filter(Boolean).join(' / ')">
              {{ [product.brand, product.model].filter(Boolean).join(' / ') || '暂无品牌型号' }}
            </p>
            <ScreenVariantList :product="product" @select="member => selectScreenVariant(product, member)" />
              <div class="product-footer">
              <div>
                <small v-if="commodityDisplayPrice(product) !== null">{{ product.display_price_label || '媒体价格' }}</small>
                <strong v-if="commodityDisplayPrice(product) !== null">¥{{ formatPrice(commodityDisplayPrice(product)) }}</strong>
                <strong v-else class="price-unavailable">暂无标价</strong>
              </div>
                <div class="product-actions">
                  <el-button
                    size="small"
                    plain
                    class="option-button"
                    @click.stop="toggleProduct(product)"
                  >
                    <el-icon><SetUp /></el-icon>
                    选配
                  </el-button>
                  <el-button
                    size="small"
                    v-if="!product.is_brand_series"
                    :type="isCustomized(product) ? 'primary' : 'default'"
                    plain
                    @click.stop="openCustomization(product)"
                  >
                    {{ isCustomized(product) ? '已定制' : '定制' }}
                  </el-button>
                  <el-button
                    size="small"
                    type="primary"
                    class="screen-general-select"
                    plain
                    @click.stop="toggleProduct(product)"
                  >
                    <el-icon><Plus /></el-icon>
                    {{ isSelected(product) ? '继续选择' : '选择' }}
                  </el-button>
                </div>
              </div>
            <div v-if="isSelected(product)" class="configured-selections" @click.stop>
              <span class="configured-selections-label">已选择 {{ selectionsForProduct(product).length }} 项产品</span>
              <div
                v-for="selection in selectionsForProduct(product)"
                :key="selection._solution_picker_key"
                class="configured-selection"
                role="group"
                :aria-label="`已选择产品：${selection.name} ${selection.model || ''}`"
              >
                <div class="configured-selection-copy">
                  <strong>{{ selection.name }}</strong>
                  <span>{{ selection.model || '暂无型号' }} · ×{{ selection._solution_option_config.quantity }}</span>
                </div>
                <div class="configured-selection-actions">
                  <el-button size="small" link type="primary" @click="toggleProduct(selection)">调整选配</el-button>
                  <el-button size="small" link type="primary" @click="openCustomization(selection)">{{ isCustomized(selection) ? '已定制' : '定制' }}</el-button>
                  <el-button size="small" link type="danger" @click="removeSelection(selection)">移除</el-button>
                </div>
              </div>
            </div>
          </div>
        </article>

        <div v-if="!loading && !products.length" class="picker-empty">
          <el-empty description="没有找到符合条件的商城商品" :image-size="72">
            <el-button plain @click="keyword = ''; topCategoryId = null; secondCategoryId = null; thirdCategoryId = null; fourthCategoryId = null; search()">
              <el-icon><Box /></el-icon>查看全部商品
            </el-button>
          </el-empty>
        </div>
      </div>

      <BrandSeriesPicker v-if="activeBrandSeries" :key="activeBrandSeries.id" ref="brandSeriesPickerRef" :series="activeBrandSeries" :initial-selected-ids="selectionsForProduct(activeBrandSeries).map(row => row.id)" @confirm="confirmBrandSeries" @close="activeBrandSeries = null" />

      <QuoteCustomizationDialog
        v-model="customizationVisible"
        :product-name="customizationProduct?.name || ''"
        :value="customizationFor(customizationProduct)"
        save-text="保存并选择商品"
        @save="saveCustomization"
        @clear="clearCustomization"
      />

      <ProductFeedbackRecordsDialog
        v-model="productFeedbackRecordsVisible"
        :product="productFeedbackRecordsProduct"
        :initial-tab="productFeedbackInitialTab"
        @summary="setProductFeedbackOpenCount"
      />

      <MallPricePreferenceDrawer
        v-model="pricePreferenceVisible"
        @saved="handlePricePreferenceSaved"
      />

      <div v-if="total > pagination.pageSize" class="picker-pagination">
        <el-pagination
          v-model:current-page="pagination.page"
          :page-size="pagination.pageSize"
          :total="total"
          layout="prev, pager, next"
          background
          @current-change="loadProducts"
        />
      </div>

      <div v-if="!hideFooter" class="picker-confirm-bar">
        <span>已选择 <strong>{{ selectedList.length }}</strong> 项商品</span>
        <el-button type="primary" :disabled="!selectedList.length" @click="confirmSelection">
          {{ productBusiness ? '确认添加到产品清单' : `确认添加到${roomName || '当前教室'}` }}
        </el-button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.picker-shell {
  min-height: 100%;
  padding: 0 2px 24px;
}

.solution-mall-picker-panel {
  min-height: 100%;
}

.picker-toolbar {
  position: sticky;
  top: 0;
  z-index: 3;
  display: grid;
  grid-template-columns: minmax(250px, 1fr) minmax(300px, 1fr) auto 34px;
  align-items: end;
  gap: 12px;
  margin-bottom: 14px;
  padding: 11px 12px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: rgba(248, 250, 252, 0.96);
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.035);
  backdrop-filter: blur(8px);
}

.toolbar-field {
  display: grid;
  min-width: 0;
  gap: 6px;
}

.toolbar-label {
  color: #475569;
  font-size: 11px;
  font-weight: 600;
}

.catalog-picker {
  min-width: 0;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 120px), 1fr));
  gap: 8px;
}

.refresh-button {
  width: 34px;
  height: 32px;
  padding: 0;
}

.price-setting-button {
  min-height: 32px;
  gap: 6px;
  color: #1d4ed8;
  border-color: #bfdbfe;
  background: #eff6ff;
}

.product-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  min-height: 280px;
}

.product-card {
  display: grid;
  grid-template-columns: 124px minmax(0, 1fr);
  min-height: 158px;
  overflow: hidden;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  transition: border-color 180ms ease, box-shadow 180ms ease, transform 180ms ease;
}

.product-card:hover {
  border-color: #bfdbfe;
  box-shadow: 0 10px 24px rgba(37, 99, 235, 0.09);
  transform: translateY(-2px);
}

.product-card.selected {
  border-color: #2563eb;
  background: #f8fbff;
  box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.1);
}

.product-image {
  overflow: hidden;
  border-right: 1px solid #eef2f7;
  background: #f8fafc;
  cursor: zoom-in;
}

.product-image :deep(.el-image),
.image-placeholder {
  width: 100%;
  height: 100%;
}

.product-image :deep(.el-image) {
  box-sizing: border-box;
  padding: 8px;
}

.product-image :deep(.el-image__inner) {
  object-fit: contain;
}

.image-placeholder {
  display: grid;
  place-items: center;
  color: #94a3b8;
  font-size: 30px;
}

.product-copy {
  display: flex;
  min-width: 0;
  padding: 13px 14px;
  flex-direction: column;
}

.product-context {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: #64748b;
  font-size: 11px;
}

.product-context span {
  min-width: 0;
  flex: 1 1 auto;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.product-context em {
  flex: 0 0 auto;
  padding: 2px 6px;
  border-radius: 4px;
  color: #0f766e;
  background: #ecfdf5;
  font-style: normal;
}

.product-context-actions {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 6px;
}

.product-feedback-control {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 4px;
}

.product-feedback-button {
  display: inline-flex;
  height: 24px;
  align-items: center;
  justify-content: center;
  gap: 4px;
  padding: 0 7px;
  border: 1px solid #bfdbfe;
  border-radius: 5px;
  color: #2563eb;
  background: #eff6ff;
  cursor: pointer;
  font: inherit;
  font-size: 11px;
  font-weight: 600;
  line-height: 1;
  white-space: nowrap;
}

.product-feedback-button svg {
  width: 13px;
  height: 13px;
}

.product-feedback-button:hover,
.product-feedback-button:focus-visible {
  border-color: #93c5fd;
  color: #1d4ed8;
  background: #dbeafe;
  outline: 0;
}

.product-feedback-count {
  display: inline-flex;
  min-width: 18px;
  height: 18px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  padding: 0 4px;
  border: 2px solid #fff;
  border-radius: 999px;
  color: #fff;
  background: #ef4444;
  box-shadow: 0 1px 4px rgba(153, 27, 27, 0.24);
  cursor: pointer;
  font: inherit;
  font-size: 10px;
  font-weight: 700;
  line-height: 1;
  font-variant-numeric: tabular-nums;
}

.product-feedback-count:hover,
.product-feedback-count:focus-visible {
  background: #dc2626;
  outline: 2px solid #fecaca;
  outline-offset: 1px;
}

.product-copy h3 {
  display: -webkit-box;
  min-height: 40px;
  margin: 7px 0 3px;
  overflow: hidden;
  color: #172033;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.45;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.product-meta {
  margin: 0 0 10px;
  overflow: hidden;
  color: #64748b;
  font-size: 12px;
  line-height: 1.5;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.product-footer {
  display: flex;
  align-items: end;
  justify-content: space-between;
  gap: 10px;
  margin-top: auto;
}

.product-footer small,
.product-footer strong {
  display: block;
}

.product-footer small {
  color: #94a3b8;
  font-size: 10px;
}

.product-footer strong {
  margin-top: 2px;
  color: #dc2626;
  font-size: 15px;
  font-variant-numeric: tabular-nums;
}

.product-footer strong.price-unavailable { color: #94a3b8; font-size: 14px; }

.product-footer :deep(.el-button) {
  min-width: 94px;
}

.product-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}

.product-actions :deep(.el-button) {
  min-width: 66px;
  margin: 0;
  padding-inline: 8px;
}

.product-actions :deep(.option-button) {
  color: #2563eb;
  border-color: #bfdbfe;
  background: #eff6ff;
}

.configured-selections {
  display: grid;
  gap: 8px;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.configured-selections-label {
  color: var(--el-color-primary);
  font-size: var(--el-font-size-extra-small);
}

.configured-selection {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 12px;
}

.configured-selection-copy {
  display: grid;
  min-width: 0;
  gap: 2px;
  font-size: var(--el-font-size-extra-small);
  overflow-wrap: anywhere;
}

.configured-selection-copy strong {
  color: var(--el-text-color-primary);
  font-weight: 500;
}

.configured-selection-copy span {
  color: var(--el-text-color-secondary);
}

.configured-selection-actions {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
}

.configured-selection-actions :deep(.el-button) {
  margin: 0;
}

.picker-empty {
  grid-column: 1 / -1;
  display: grid;
  min-height: 320px;
  place-items: center;
}

.picker-pagination {
  display: flex;
  justify-content: center;
  padding-top: 20px;
}

.picker-confirm-bar {
  position: sticky;
  bottom: 0;
  z-index: 4;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-top: 16px;
  padding: 12px 14px;
  border-top: 1px solid #dbe4f0;
  background: rgba(255, 255, 255, 0.97);
  box-shadow: 0 -8px 20px rgba(15, 23, 42, 0.06);
  backdrop-filter: blur(8px);
}

.picker-confirm-bar span {
  color: #475569;
  font-size: 13px;
}

.picker-confirm-bar strong {
  color: #1d4ed8;
  font-size: 18px;
}

@media (max-width: 980px) {
  .picker-toolbar {
    grid-template-columns: 1fr auto 34px;
  }

  .product-grid {
    grid-template-columns: 1fr;
  }

  .toolbar-catalog {
    grid-column: 1 / -1;
    grid-row: 2;
  }
}

@media (max-width: 640px) {
  .product-card {
    grid-template-columns: 110px minmax(0, 1fr);
  }

}
@media (min-width: 768px) {
  .has-screen-variants .screen-aggregate-meta,
  .has-screen-variants .product-footer > div:first-child,
  .has-screen-variants .screen-general-select { display: none; }
  .has-screen-variants .product-footer { justify-content: flex-end; }
}
</style>
