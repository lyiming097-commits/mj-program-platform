<script setup>
import { displayCategoryPath, useDesktopCategoryControls } from '../utils/categoryDesktop'
import { computed, nextTick, ref, watch } from 'vue'
import { Check, ChevronRight, Image as ImageIcon, PackagePlus, RefreshCw, Search } from 'lucide-vue-next'

import { archiveProductOptionLabel, normalizeOptionalProductArchiveIds } from '../utils/tempProductArchiveFields'

const desktopCategories = useDesktopCategoryControls()

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  products: { type: Array, default: () => [] },
  selectedIds: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
  loadError: { type: String, default: '' },
})

const emit = defineEmits(['update:modelValue', 'confirm', 'retry'])

const searchInput = ref(null)
const keyword = ref('')
const rootCategory = ref('')
const secondCategory = ref('')
const thirdCategory = ref('')
const fourthCategory = ref('')
const currentPage = ref(1)
const draftIds = ref(new Set())
const pageSize = 36

function productArchiveId(product) {
  return Number(product?.product_archive_id || 0)
}

function categoryPath(product) {
  const source = Array.isArray(product?.category_path) ? product.category_path : []
  const path = source
    .map(item => String(item?.name ?? item ?? '').trim())
    .filter(Boolean)
  if (!path.length && product?.category_name) path.push(String(product.category_name).trim())
  return desktopCategories.value ? displayCategoryPath(path) : path
}

function distinct(values) {
  return [...new Set(values.filter(Boolean))]
}

const rootCategories = computed(() => distinct(
  props.products.map(product => categoryPath(product)[0]),
))

const secondCategories = computed(() => distinct(
  props.products
    .filter(product => !rootCategory.value || categoryPath(product)[0] === rootCategory.value)
    .map(product => categoryPath(product)[1]),
))

const thirdCategories = computed(() => distinct(
  props.products
    .filter(product => {
      const path = categoryPath(product)
      return (!rootCategory.value || path[0] === rootCategory.value)
        && (!secondCategory.value || path[1] === secondCategory.value)
    })
    .map(product => categoryPath(product)[2]),
))

const fourthCategories = computed(() => distinct(props.products.map(categoryPath)
  .filter(path => path[0] === rootCategory.value && path[1] === secondCategory.value && path[2] === thirdCategory.value)
  .map(path => path[3])))
const filteredProducts = computed(() => {
  const searchText = keyword.value.trim().toLocaleLowerCase('zh-CN')
  return props.products.filter(product => {
    const path = categoryPath(product)
    if (rootCategory.value && path[0] !== rootCategory.value) return false
    if (secondCategory.value && path[1] !== secondCategory.value) return false
    if (thirdCategory.value && path[2] !== thirdCategory.value) return false
    if (fourthCategory.value && path[3] !== fourthCategory.value) return false
    if (!searchText) return true
    const searchable = [
      product.name,
      product.full_name,
      product.model,
      product.brand,
      product.kingdee_code,
      ...path,
    ].map(value => String(value || '').toLocaleLowerCase('zh-CN')).join(' ')
    return searchable.includes(searchText)
  })
})

const visibleProducts = computed(() => {
  const start = (currentPage.value - 1) * pageSize
  return filteredProducts.value.slice(start, start + pageSize)
})

const selectedCount = computed(() => draftIds.value.size)

function isSelected(product) {
  return draftIds.value.has(productArchiveId(product))
}

function toggleProduct(product) {
  const id = productArchiveId(product)
  if (!id) return
  const next = new Set(draftIds.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  draftIds.value = next
}

function resetFilters() {
  keyword.value = ''
  rootCategory.value = ''
  secondCategory.value = ''
  thirdCategory.value = ''
  fourthCategory.value = ''
  currentPage.value = 1
}

function selectRoot(value) {
  rootCategory.value = value || ''
  secondCategory.value = ''
  thirdCategory.value = ''
  fourthCategory.value = ''
  currentPage.value = 1
}

function selectSecond(value) {
  secondCategory.value = value || ''
  thirdCategory.value = ''
  fourthCategory.value = ''
  currentPage.value = 1
}

function selectThird(value) {
  fourthCategory.value = ''
  thirdCategory.value = value || ''
  currentPage.value = 1
}

function selectFourth(value) {
  fourthCategory.value = value || ''
  currentPage.value = 1
}

function closeDrawer() {
  emit('update:modelValue', false)
}

function beforeClose(done) {
  done()
}

function confirmSelection() {
  emit('confirm', [...draftIds.value])
  closeDrawer()
}

watch(keyword, () => { currentPage.value = 1 })

watch(() => props.modelValue, async visible => {
  if (!visible) return
  draftIds.value = new Set(normalizeOptionalProductArchiveIds(props.selectedIds))
  resetFilters()
  await nextTick()
  searchInput.value?.focus?.()
})
</script>

<template>
  <el-drawer
    :model-value="modelValue"
    direction="rtl"
    size="72vw"
    append-to-body
    modal
    :z-index="2400"
    :close-on-click-modal="true"
    :before-close="beforeClose"
    class="optional-product-picker-drawer is-second-level-product-drawer"
    modal-class="optional-product-picker-mask"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <template #header>
      <div class="picker-heading">
        <span class="picker-heading-icon"><PackagePlus :size="20" /></span>
        <div>
          <small>产品档案</small>
          <h2>选择选配件</h2>
          <p>可选择多个产品，确认后写入当前临时商品</p>
        </div>
      </div>
    </template>

    <div class="picker-layout">
      <div class="picker-toolbar">
        <label class="toolbar-search">
          <span>搜索产品</span>
          <el-input ref="searchInput" v-model="keyword" clearable placeholder="输入产品简称、名称、型号或品牌">
            <template #prefix><Search :size="15" /></template>
          </el-input>
        </label>
        <div :class="{ 'with-fourth': desktopCategories && fourthCategories.length }" class="toolbar-categories">
          <span>产品分类</span>
          <div>
            <el-select :model-value="rootCategory" clearable filterable placeholder="一级分类" @change="selectRoot">
              <el-option v-for="name in rootCategories" :key="name" :label="name" :value="name" />
            </el-select>
            <ChevronRight :size="15" />
            <el-select :model-value="secondCategory" clearable filterable placeholder="二级分类" :disabled="!rootCategory" @change="selectSecond">
              <el-option v-for="name in secondCategories" :key="name" :label="name" :value="name" />
            </el-select>
            <ChevronRight :size="15" />
            <el-select :model-value="thirdCategory" clearable filterable placeholder="三级分类" :disabled="!secondCategory" @change="selectThird">
              <el-option v-for="name in thirdCategories" :key="name" :label="name" :value="name" />
            </el-select>
            <ChevronRight v-if="desktopCategories && fourthCategories.length" :size="15" />
            <el-select v-if="desktopCategories && fourthCategories.length" :model-value="fourthCategory" clearable filterable placeholder="子分类" :disabled="!thirdCategory" @change="selectFourth">
              <el-option v-for="name in fourthCategories" :key="name" :label="name" :value="name" />
            </el-select>
          </div>
        </div>
      </div>

      <div class="picker-results-heading">
        <div>
          <strong>产品列表</strong>
          <span>共 {{ filteredProducts.length }} 个产品</span>
        </div>
        <span class="selected-summary">已选择 <strong>{{ selectedCount }}</strong> 个</span>
      </div>

      <div v-loading="loading" class="picker-results">
        <div v-if="loadError && !loading" class="picker-state">
          <el-empty :description="loadError" :image-size="72">
            <el-button plain @click="emit('retry')"><RefreshCw :size="15" />重新加载</el-button>
          </el-empty>
        </div>

        <div v-else-if="visibleProducts.length" class="product-grid">
          <button
            v-for="product in visibleProducts"
            :key="product.product_archive_id"
            type="button"
            class="product-card"
            :class="{ selected: isSelected(product) }"
            :aria-pressed="isSelected(product)"
            @click="toggleProduct(product)"
          >
            <span class="product-image">
              <el-image v-if="product.image_url" :src="product.image_url" fit="contain">
                <template #error><span class="image-placeholder"><ImageIcon :size="24" /></span></template>
              </el-image>
              <span v-else class="image-placeholder"><ImageIcon :size="24" /></span>
              <span v-if="isSelected(product)" class="selected-mark"><Check :size="14" /></span>
            </span>
            <span class="product-copy">
              <small>{{ categoryPath(product).join(' / ') || '未分类' }}</small>
              <strong :title="product.name || product.full_name">{{ product.name || product.full_name || `产品档案 #${product.product_archive_id}` }}</strong>
              <span :title="product.full_name">{{ product.full_name || '暂无产品名称' }}</span>
              <em>{{ [product.brand, product.model].filter(Boolean).join(' / ') || '暂无品牌型号' }}</em>
            </span>
            <span class="select-label">{{ isSelected(product) ? '已选择' : '选择' }}</span>
          </button>
        </div>

        <div v-else-if="!loading" class="picker-state">
          <el-empty description="没有找到符合条件的产品" :image-size="72">
            <el-button plain @click="resetFilters">清除筛选</el-button>
          </el-empty>
        </div>
      </div>

      <el-pagination
        v-if="filteredProducts.length > pageSize"
        v-model:current-page="currentPage"
        class="picker-pagination"
        :page-size="pageSize"
        :total="filteredProducts.length"
        layout="prev, pager, next"
        background
      />
    </div>

    <template #footer>
      <div class="picker-footer">
        <span>已选择 <strong>{{ selectedCount }}</strong> 个选配产品</span>
        <div>
          <el-button @click="closeDrawer">取消</el-button>
          <el-button type="primary" @click="confirmSelection">确认选择</el-button>
        </div>
      </div>
    </template>
  </el-drawer>
</template>

<style scoped>
.picker-heading { display: flex; min-width: 0; align-items: center; gap: 12px; }
.picker-heading-icon { display: grid; width: 40px; height: 40px; flex: 0 0 40px; place-items: center; border-radius: 8px; color: #2563eb; background: #eff6ff; }
.picker-heading > div { min-width: 0; }
.picker-heading small { color: #2563eb; font-size: 11px; font-weight: 700; }
.picker-heading h2 { margin: 2px 0 0; color: #0f172a; font-size: 18px; font-weight: 700; }
.picker-heading p { margin: 3px 0 0; color: #64748b; font-size: 12px; }

.picker-layout { display: flex; min-height: 100%; flex-direction: column; }
.picker-toolbar { display: grid; grid-template-columns: minmax(240px, .8fr) minmax(480px, 1.5fr); gap: 14px; padding: 14px; border: 1px solid #e2e8f0; border-radius: 8px; background: #f8fafc; }
.picker-toolbar label,
.toolbar-categories { display: grid; min-width: 0; gap: 6px; }
.picker-toolbar label > span,
.toolbar-categories > span { color: #475569; font-size: 12px; font-weight: 700; }
.toolbar-categories > div { display: grid; grid-template-columns: minmax(0, 1fr) 15px minmax(0, 1fr) 15px minmax(0, 1fr); align-items: center; gap: 5px; }
.toolbar-categories svg { color: #94a3b8; }

.picker-results-heading { display: flex; min-height: 52px; align-items: center; justify-content: space-between; gap: 16px; }
.picker-results-heading > div { display: flex; align-items: baseline; gap: 9px; }
.picker-results-heading strong { color: #0f172a; font-size: 15px; }
.picker-results-heading span { color: #64748b; font-size: 12px; }
.selected-summary strong { color: #2563eb; font-size: 17px; font-variant-numeric: tabular-nums; }

.picker-results { min-height: 310px; }
.product-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
.product-card { position: relative; display: grid; min-width: 0; min-height: 132px; grid-template-columns: 96px minmax(0, 1fr); overflow: hidden; border: 1px solid #e2e8f0; border-radius: 8px; padding: 0; color: inherit; background: #fff; text-align: left; cursor: pointer; transition: border-color 160ms ease, background 160ms ease, box-shadow 160ms ease; }
.product-card:hover { border-color: #93c5fd; }
.product-card:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
.product-card.selected { border-color: #2563eb; background: #f8fbff; box-shadow: 0 0 0 2px rgba(37, 99, 235, .08); }
.product-image { position: relative; display: block; overflow: hidden; border-right: 1px solid #eef2f7; background: #f8fafc; }
.product-image :deep(.el-image),
.image-placeholder { display: grid; width: 100%; height: 100%; place-items: center; color: #94a3b8; }
.selected-mark { position: absolute; top: 7px; right: 7px; display: grid; width: 22px; height: 22px; place-items: center; border-radius: 50%; color: #fff; background: #2563eb; box-shadow: 0 2px 6px rgba(37, 99, 235, .28); }
.product-copy { display: flex; min-width: 0; padding: 11px 12px 34px; flex-direction: column; }
.product-copy small,
.product-copy > span,
.product-copy em,
.product-copy strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.product-copy small { color: #64748b; font-size: 10px; }
.product-copy strong { margin-top: 8px; color: #172033; font-size: 14px; font-weight: 700; }
.product-copy > span { margin-top: 4px; color: #475569; font-size: 12px; }
.product-copy em { margin-top: auto; padding-top: 8px; color: #64748b; font-size: 11px; font-style: normal; }
.select-label { position: absolute; right: 12px; bottom: 10px; color: #2563eb; font-size: 12px; font-weight: 700; }
.picker-state { display: grid; min-height: 310px; place-items: center; border: 1px dashed #dbe4ee; border-radius: 8px; background: #fbfdff; }
.picker-pagination { justify-content: center; margin-top: 18px; }

.picker-footer { display: flex; width: 100%; align-items: center; justify-content: space-between; gap: 16px; }
.picker-footer > span { color: #475569; font-size: 13px; }
.picker-footer > span strong { color: #2563eb; font-size: 18px; font-variant-numeric: tabular-nums; }
.picker-footer > div { display: flex; gap: 8px; }

:global(.optional-product-picker-drawer .el-drawer__header) { margin-bottom: 0; padding: 16px 18px; border-bottom: 1px solid #e2e8f0; }
:global(.optional-product-picker-drawer .el-drawer__body) { overflow: auto; padding: 14px 18px 20px; background: #f8fafc; }
:global(.optional-product-picker-drawer .el-drawer__footer) { padding: 12px 18px; border-top: 1px solid #e2e8f0; background: #fff; }

@media (max-width: 1180px) {
  .product-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .picker-toolbar { grid-template-columns: 1fr; }
}

@media (max-width: 720px) {
  :global(.optional-product-picker-drawer) { width: 96vw !important; }
  .toolbar-categories > div { grid-template-columns: 1fr; }
  .toolbar-categories svg { display: none; }
  .product-grid { grid-template-columns: 1fr; }
  .picker-footer { align-items: stretch; flex-direction: column; }
  .picker-footer > div { justify-content: flex-end; }
}
.toolbar-categories.with-fourth > div { grid-template-columns: minmax(0, 1fr) 15px minmax(0, 1fr) 15px minmax(0, 1fr) 15px minmax(0, 1fr); }
</style>
