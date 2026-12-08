<template>
  <div class="temp-edit" :class="{ embedded: props.embedded }" v-loading="loading">
    <div class="page-head">
      <div>
        <div class="eyebrow">{{ localProductMode ? (quickMode ? `${localProductLabel}快速录入` : `${localProductLabel}维护`) : (quickMode ? '临时商品快速补录' : '临时商品维护') }}</div>
        <h2 class="page-title">
          <el-icon><Edit /></el-icon>
          {{ localProductMode ? (isEdit ? `编辑${localProductLabel}` : `快速录入${localProductLabel}`) : (isEdit ? '编辑临时商品' : '快速录入临时商品') }}
        </h2>
        <div v-if="quickMode" class="page-subtitle">{{ localProductMode ? `${localProductLabel}保存后即可在商城本地维护` : '先放进临时产品，后续再补全资料或转正式商品' }}</div>
      </div>
      <div class="head-actions">
        <el-button plain @click="cancelEdit">{{ props.embedded ? '关闭' : '取消' }}</el-button>
      </div>
    </div>

    <el-form ref="formRef" :model="form" label-position="top" class="edit-form" :class="{ 'quick-form': quickMode }">
      <section class="form-section main-section">
        <div class="section-title">
          <h3>{{ quickMode ? '关键商品信息' : '基础信息' }}</h3>
          <span>{{ quickMode ? '保存草稿仅需产品简称；提交转正时按产品档案新增产品的必填项校验' : '商品进入报价前的核心资料' }}</span>
        </div>
        <el-row :gutter="14">
          <el-col :xs="24" :sm="12">
            <el-form-item label="产品简称" prop="name" :rules="[{ required: true, message: '请输入产品简称' }]">
              <el-input v-model="form.name" maxlength="200" placeholder="商城卡片和详情页的主标题" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12">
            <el-form-item label="产品名称">
              <el-input v-model="form.full_name" maxlength="255" placeholder="产品的完整名称，用于商城副标题和详情资料" />
            </el-form-item>
          </el-col>
          <el-col v-if="!localProductMode" :xs="24" :sm="12" class="desktop-product-type">
            <el-form-item label="产品类型（临时）" prop="product_type">
              <el-input v-model="form.product_type" maxlength="200" placeholder="请输入产品类型（临时）" aria-label="产品类型（临时）" />
            </el-form-item>
          </el-col>
          <el-col v-if="!localProductMode" :span="24">
            <el-form-item label="分类">
              <ProductCategoryPicker
                v-model="form.target_category_id"
                :categories="categories"
                :show-labels="true"
                @change="syncCategoryName"
                @add-third="openAddThirdCategory"
                @add-fourth="parent => openAddCategory(parent, 4)"
              />
              <div class="category-help">分类来自产品档案，临时新增的分类在审核转正后生效。</div>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12">
            <el-form-item label="单位">
              <el-input v-model="form.unit" placeholder="台 / 个 / 套" />
              <div v-if="quickMode" class="unit-picks">
                <button v-for="unit in unitOptions" :key="unit" type="button" :class="{ on: form.unit === unit }" @click="form.unit = unit">{{ unit }}</button>
              </div>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12">
            <el-form-item
              label="品牌"
              prop="brand"
              :rules="[]"
            >
              <el-input
                v-model="form.brand"
                :disabled="isOwnTargetCatalogSelected"
                :placeholder="isOwnTargetCatalogSelected ? '迈杰自有产品默认品牌' : '请输入品牌；未知可填待确认品牌'"
              />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12">
            <el-form-item label="型号">
              <el-input v-model="form.model" placeholder="请输入型号" />
            </el-form-item>
          </el-col>
          <template v-if="!quickMode || advancedOpen">
            <el-col :xs="24" :sm="12">
              <el-form-item label="金蝶代码">
                <el-input v-model="form.kingdee_code" maxlength="128" placeholder="保存草稿可不填，提交转正时必填" />
              </el-form-item>
            </el-col>
            <el-col :xs="24" :sm="12">
              <el-form-item label="包装方式">
                <el-input v-model="form.packaging_method" type="textarea" :rows="2" placeholder="例如：纸箱包装，1 台/箱" />
              </el-form-item>
            </el-col>
            <el-col :xs="24" :sm="12">
              <el-form-item label="配置信息">
                <el-input v-model="form.configuration_info" type="textarea" :rows="2" placeholder="填写产品组成或标准配置" />
              </el-form-item>
            </el-col>
          </template>
          <template v-if="quickMode">
            <el-col :xs="24" :sm="12">
              <el-form-item label="指导价">
                <el-input-number v-model="form.guide_price" :min="0" :precision="2" :step="100" />
              </el-form-item>
            </el-col>
            <el-col :xs="24" :sm="12">
              <el-form-item label="成本价">
                <el-input-number v-if="canEditA1" v-model="form.cost_price" :min="0" :precision="2" :step="100" />
                <span v-else title="由商城管理员或 A1 核价员维护">{{ form.cost_price == null ? '待核价' : form.cost_price }}</span>
              </el-form-item>
            </el-col>
          </template>
        </el-row>
      </section>

      <section v-if="!localProductMode" class="form-section archive-fields-section">
        <div class="section-title">
          <h3>产品档案补充资料</h3>
          <span>草稿阶段均可选填；提交转正时仅按产品档案新增产品的必填项校验</span>
        </div>
        <el-row :gutter="14">
          <el-col :xs="24" :sm="12">
            <el-form-item label="生命周期">
              <el-select v-model="form.lifecycle" clearable placeholder="请选择生命周期">
                <el-option v-for="option in PRODUCT_LIFECYCLE_OPTIONS" :key="option" :label="option" :value="option" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="包装尺寸（长 × 宽 × 高）">
              <div class="package-size-editor">
                <label v-for="field in packageDimensionFields" :key="field.key">
                  <span>{{ field.label }}</span>
                  <el-input-number
                    v-model="form.package_size[field.key]"
                    :min="0"
                    :max="999999999999"
                    :precision="6"
                    :controls="false"
                    :placeholder="field.label"
                  />
                  <em>cm</em>
                </label>
                <div class="package-volume">
                  <span>包装体积</span>
                  <strong>{{ packageVolume || '--' }}</strong>
                  <em>m³</em>
                </div>
              </div>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12">
            <el-form-item label="产品毛重">
              <div class="gross-weight-editor">
                <el-input-number
                  v-model="form.gross_weight"
                  :min="0"
                  :max="999999999999"
                  :precision="6"
                  :controls="false"
                  placeholder="请输入产品毛重"
                />
                <span>kg</span>
              </div>
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="选配件">
              <div class="optional-product-field">
                <button
                  type="button"
                  class="optional-product-trigger"
                  aria-haspopup="dialog"
                  @click="openOptionalProductPicker"
                >
                  <span class="optional-product-trigger-icon"><el-icon><Plus /></el-icon></span>
                  <span>
                    <strong>选择产品</strong>
                    <small>{{ selectedOptionalProductRows.length ? `已选择 ${selectedOptionalProductRows.length} 个选配产品` : '从产品档案已同步产品中选择' }}</small>
                  </span>
                  <em>{{ optionalProductsLoading ? '加载中' : '打开选择' }}</em>
                </button>
                <div v-if="selectedOptionalProductRows.length" class="optional-product-selected-list">
                  <div v-for="row in selectedOptionalProductRows" :key="row.id" class="optional-product-selected-row">
                    <span :title="row.label">{{ row.label }}</span>
                    <button type="button" :aria-label="`移除${row.label}`" @click="removeOptionalProduct(row.id)">
                      <el-icon><Close /></el-icon>
                    </button>
                  </div>
                </div>
              </div>
            </el-form-item>
          </el-col>
        </el-row>
      </section>

      <section v-if="quickMode" class="quick-toggle-section">
        <button type="button" class="quick-toggle" :class="{ open: advancedOpen }" @click="advancedOpen = !advancedOpen">
          <span>
            <strong>{{ advancedOpen ? '收起补充资料' : '补充更多资料' }}</strong>
            <small>图片、产品参数和商城基础资料</small>
          </span>
          <em>{{ advancedOpen ? '收起' : '展开' }}</em>
        </button>
      </section>

      <section v-if="!quickMode" class="form-section">
        <div class="section-title">
          <h3>价格信息</h3>
          <span>用于报价、转正式库和内部核算</span>
        </div>
          <el-row :gutter="14">
            <el-col :xs="24" :sm="12">
            <el-form-item label="指导价">
              <el-input-number v-model="form.guide_price" :min="0" :precision="2" :step="100" />
            </el-form-item>
            </el-col>
            <el-col :xs="24" :sm="12">
            <el-form-item label="成本价">
              <el-input-number v-if="canEditA1" v-model="form.cost_price" :min="0" :precision="2" :step="100" />
              <span v-else title="由商城管理员或 A1 核价员维护">{{ form.cost_price == null ? '待核价' : form.cost_price }}</span>
            </el-form-item>
          </el-col>
        </el-row>
      </section>

      <section
        v-if="!quickMode || advancedOpen"
        class="form-section media-parameter-section"
        :class="{ 'is-image-dragging': imageSectionDragging }"
        @dragenter.prevent="onImageSectionDragEnter"
        @dragover.prevent="onImageSectionDragOver"
        @dragleave.prevent="onImageSectionDragLeave"
        @drop.prevent="onImageSectionDrop"
      >
        <div class="section-title">
          <h3>图片与产品参数</h3>
          <span>与商城商品卡片、详情页的展示内容保持一致</span>
        </div>
        <div v-if="imageSectionDragging" class="media-drop-overlay" aria-hidden="true">
          <el-icon :size="30"><Upload /></el-icon>
          <strong>释放图片以上传</strong>
          <span>整块区域均可拖拽上传</span>
        </div>
        <el-form-item label="商品图片">
          <div class="img-gallery">
            <div v-for="(img, idx) in form.images" :key="idx" class="img-card">
              <el-image :src="img" fit="cover" class="img-thumb" :preview-src-list="[img]">
                <template #error><div class="img-err"><el-icon><PictureFilled /></el-icon></div></template>
              </el-image>
              <el-button class="img-del" type="danger" circle size="small" @click="form.images.splice(idx, 1)">
                <el-icon><Close /></el-icon>
              </el-button>
            </div>
            <FileDropZone accept="image/*" multiple class="img-card img-add" @files="onImageFiles">
              <el-icon :size="26"><Plus /></el-icon>
              <span>上传图片</span>
              <small>可拖拽或粘贴</small>
            </FileDropZone>
          </div>
        </el-form-item>
        <el-form-item label="产品参数">
          <div class="parameter-editor">
            <label>
              <span>方案参数</span>
              <el-input v-model="parameterDraft.scheme" type="textarea" :rows="9" placeholder="例如：1. 额定功率：30W  2. 工作电压：220V" />
            </label>
            <label>
              <span>招标参数</span>
              <el-input v-model="parameterDraft.tender" type="textarea" :rows="9" placeholder="例如：1. 额定功率：30W  2. 工作电压：220V" />
            </label>
            <label>
              <span>投标参数</span>
              <el-input v-model="parameterDraft.bid" type="textarea" :rows="9" placeholder="例如：1. 额定功率：30W  2. 工作电压：220V" />
            </label>
          </div>
          <p class="parameter-format-help">填写格式：每条参数单独一行，也可使用“1. 参数”“（2）参数”或“参数 3：内容”等明确编号。系统只按换行和这些编号自动拆分，展示时会隐藏编号；“/”会作为参数正文完整保留。</p>
        </el-form-item>
      </section>

      <div class="form-actions">
        <el-button v-if="!isHistoryPick" type="primary" :loading="saving" @click="handleSave('list')">
          <el-icon><Check /></el-icon>
          保存
        </el-button>
        <el-button v-if="isEdit && !isHistoryPick && !localProductMode" type="warning" :loading="saving" @click="handleSave('submit')">
          <el-icon><Upload /></el-icon>
          保存并提交审核
        </el-button>
      </div>
    </el-form>

    <OptionalProductPickerDrawer
      v-model="optionalProductPickerVisible"
      :products="optionalProductChoices"
      :selected-ids="form.optional_product_archive_ids"
      :loading="optionalProductsLoading"
      :load-error="optionalProductsLoadError"
      @retry="loadOptionalProducts"
      @confirm="applyOptionalProductSelection"
    />
  </div>
</template>

<script setup>
import { ref, reactive, computed, nextTick, onMounted, onBeforeUnmount } from 'vue'
import { onBeforeRouteLeave, useRouter, useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../api'
import { useAuthStore } from '../stores/auth'
import ProductCategoryPicker from '../components/ProductCategoryPicker.vue'
import FileDropZone from '../components/FileDropZone.vue'
import OptionalProductPickerDrawer from '../components/OptionalProductPickerDrawer.vue'
import { confirmDiscardChanges, createUnsavedPromptBeforeClose } from '../utils/unsavedChanges'
import { cleanCategoryName } from '../utils/category.js'
import { splitParameterItems } from '../utils/parameterText.js'
import { missingTempProductReviewFields } from '../utils/tempProductReview'
import {
  PRODUCT_LIFECYCLE_OPTIONS,
  archiveProductOptionLabel,
  loadArchiveProductOptions,
  normalizeOptionalProductArchiveIds,
  normalizeTempProductGrossWeight,
  normalizeTempProductPackageSize,
  tempProductOptionalArchiveIds,
} from '../utils/tempProductArchiveFields'

const router = useRouter()
const authStore = useAuthStore()
const route = useRoute()
const props = defineProps({
  productId: { type: [Number, String], default: null },
  embedded: { type: Boolean, default: false },
  embeddedPick: { type: Boolean, default: false },
  targetLabel: { type: String, default: '' },
  initialData: { type: Object, default: null },
})
const emit = defineEmits(['cancel-request', 'saved'])
const effectiveProductId = computed(() => props.embedded ? props.productId : route.params.id)
const isEdit = computed(() => Boolean(effectiveProductId.value))
const quickMode = computed(() => !isEdit.value)
const localProductKind = computed(() => {
  if (route.path.startsWith('/admin/custom-products')) return 'custom'
  if (route.path.startsWith('/admin/discount-products')) return 'discount'
  return ''
})
const localProductMode = computed(() => Boolean(localProductKind.value))
const canEditA1 = computed(() => authStore.hasPermission('solution.a1.edit'))
const localProductLabel = computed(() => localProductKind.value === 'custom' ? '定制商品' : '折扣商品')
const localProductEndpoint = computed(() => localProductKind.value === 'custom' ? '/custom-products' : '/discount-products')
const localProductListPath = computed(() => localProductKind.value === 'custom' ? '/admin/custom-products' : '/admin/discount-products')
const pickMode = computed(() => props.embeddedPick || (!props.embedded && route.query.pick === '1' && route.query.solution_id))
const projectScope = computed(() => String(route.query.project_scope || 'presales'))
const isHistoryPick = computed(() => pickMode.value && route.query.project_scope === 'history')
const formRef = ref(null)
const loading = ref(false)
const saving = ref(false)
const initialEditSignature = ref('')
const advancedOpen = ref(false)
const categories = ref([])
const mallCatalogs = ref([])
const optionalProducts = ref([])
const optionalProductsLoading = ref(false)
const optionalProductsLoadError = ref('')
const optionalProductPickerVisible = ref(false)
const selectedTargetCatalogParent = ref(null)
const parameterDraft = reactive({ scheme: '', tender: '', bid: '' })
const imageSectionDragging = ref(false)
const unitOptions = ['台', '套', '个', '只', '米', '批']
const packageDimensionFields = [
  { key: 'length', label: '长' },
  { key: 'width', label: '宽' },
  { key: 'height', label: '高' },
]
const defaultOwnBrand = '迈杰'
const partnerProductTag = '合作品牌产品'

const blankForm = () => ({
  name: '',
  full_name: '',
  kingdee_code: '',
  lifecycle: '',
  packaging_method: '',
  configuration_info: '',
  package_size: { length: null, width: null, height: null, volumeM3: '' },
  gross_weight: null,
  optional_product_archive_ids: [],
  sku: '',
  category: '',
  product_type: '',
  target_category_id: null,
  target_mall_catalog_id: null,
  unit: '台',
  brand: '',
  model: '',
  guide_price: null,
  cost_price: null,
  tags: '',
  usage_guide: '',
  description: '',
  specs: '',
  images: [],
})

const form = reactive(blankForm())

const packageVolume = computed(() => normalizeTempProductPackageSize(form.package_size).volumeM3)
const optionalProductChoices = computed(() => {
  const choices = [...optionalProducts.value]
  const knownIds = new Set(choices.map(item => Number(item.product_archive_id)))
  for (const id of normalizeOptionalProductArchiveIds(form.optional_product_archive_ids)) {
    if (!knownIds.has(id)) choices.push({ product_archive_id: id, name: `产品档案 #${id}` })
  }
  return choices
})
const selectedOptionalProductRows = computed(() => {
  const choiceMap = new Map(optionalProductChoices.value.map(item => [Number(item.product_archive_id), item]))
  return normalizeOptionalProductArchiveIds(form.optional_product_archive_ids).map(id => ({
    id,
    label: archiveProductOptionLabel(choiceMap.get(id) || { product_archive_id: id }),
  }))
})

const editSignature = computed(() => JSON.stringify({
  form,
  parameterDraft,
}))
const hasUnsavedChanges = computed(() => (
  Boolean(initialEditSignature.value)
  && editSignature.value !== initialEditSignature.value
))

function markEditClean() {
  initialEditSignature.value = editSignature.value
}

async function confirmDiscard() {
  if (!hasUnsavedChanges.value) return true
  return confirmDiscardChanges({
    message: '当前临时商品有未保存修改，退出后将不会保留。',
  })
}

defineExpose({ confirmDiscard, hasUnsavedChanges })

const isOwnTargetCatalogSelected = computed(() => {
  const parent = findTargetCatalog()?.parent || selectedTargetCatalogParent.value
  return parent?.product_scope === 'own'
})

function resetForm() {
  Object.assign(form, blankForm())
  Object.assign(parameterDraft, { scheme: '', tender: '', bid: '' })
  advancedOpen.value = false
  formRef.value?.clearValidate?.()
}

function applyInitialData(value) {
  if (!value || typeof value !== 'object') return
  for (const key of [
    'name', 'full_name', 'model', 'brand', 'unit', 'guide_price', 'cost_price',
    'usage_guide', 'description', 'specs',
  ]) {
    if (value[key] !== undefined && value[key] !== null) form[key] = value[key]
  }
  form.images = parseImages(value.image_urls || value.image_url)
  Object.assign(parameterDraft, parseParameterDraft(value.archive_parameters, value.specs))
  if (
    form.images.length
    || parameterDraft.scheme
    || parameterDraft.tender
    || parameterDraft.bid
  ) advancedOpen.value = true
}

function findCategoryName(list, id) {
  for (const item of list || []) {
    if (item.id === id) return item.name
    const childName = findCategoryName(item.children || [], id)
    if (childName) return childName
  }
  return ''
}

async function loadCategories() {
  const [categoryRes] = await Promise.all([
    api.get('/categories', { params: { local_only: true, include_pending: true } }),
    loadMallCatalogs(),
  ])
  categories.value = categoryRes.data || []
}

async function loadProductCategories() {
  const res = await api.get('/categories', { params: { local_only: true, include_pending: true } })
  categories.value = res.data || []
}

async function loadMallCatalogs() {
  const catalogRes = await api.get('/product-catalogs')
  const mallRoot = findMallRoot(catalogRes.data || [])
  mallCatalogs.value = (mallRoot?.children || []).filter(item => item.product_scope !== 'temp')
}

async function loadOptionalProducts() {
  if (localProductMode.value) return
  optionalProductsLoading.value = true
  optionalProductsLoadError.value = ''
  try {
    optionalProducts.value = await loadArchiveProductOptions(api)
  } catch {
    optionalProducts.value = []
    optionalProductsLoadError.value = '产品列表加载失败，请重新加载'
  } finally {
    optionalProductsLoading.value = false
  }
}

function openOptionalProductPicker() {
  optionalProductPickerVisible.value = true
  if (!optionalProducts.value.length && !optionalProductsLoading.value) loadOptionalProducts()
}

function applyOptionalProductSelection(ids) {
  form.optional_product_archive_ids = normalizeOptionalProductArchiveIds(ids)
}

function removeOptionalProduct(id) {
  form.optional_product_archive_ids = normalizeOptionalProductArchiveIds(form.optional_product_archive_ids)
    .filter(item => item !== Number(id))
}

function packageSizeForForm(value) {
  const size = normalizeTempProductPackageSize(value)
  return {
    length: size.length === '' ? null : Number(size.length),
    width: size.width === '' ? null : Number(size.width),
    height: size.height === '' ? null : Number(size.height),
    volumeM3: size.volumeM3,
  }
}

function findMallRoot(list) {
  for (const item of list || []) {
    if (item.code === 'mall') return item
    const found = findMallRoot(item.children || [])
    if (found) return found
  }
  return null
}

function findCategoryByName(list, name) {
  for (const item of list || []) {
    if (item.name === name) return item
    const found = findCategoryByName(item.children || [], name)
    if (found) return found
  }
  return null
}

function findCategoryPath(list, id, path = []) {
  for (const item of list || []) {
    const nextPath = [...path, item]
    if (Number(item.id) === Number(id)) return nextPath
    const found = findCategoryPath(item.children || [], id, nextPath)
    if (found.length) return found
  }
  return []
}

function splitTags(value) {
  return String(value || '')
    .split(/[，,]/)
    .map(t => t.trim())
    .filter(Boolean)
}

function setTags(parts) {
  form.tags = parts.length ? parts.join(',') : ''
}

function removePartnerTag() {
  setTags(splitTags(form.tags).filter(tag => tag !== partnerProductTag))
}

function ensurePartnerTag() {
  const tags = splitTags(form.tags)
  if (!tags.includes(partnerProductTag)) tags.push(partnerProductTag)
  setTags(tags)
}

function isMaijieBrand(value) {
  const brand = String(value || '').trim()
  return brand.startsWith(defaultOwnBrand) || brand.toLowerCase().startsWith('maijie')
}

function findTargetCatalog(id = form.target_mall_catalog_id) {
  if (!id) return null
  for (const parent of mallCatalogs.value || []) {
    const find = (nodes, ancestors = []) => {
      for (const item of nodes || []) {
        if (Number(item.id) === Number(id)) {
          return { parent, child: item, ancestors }
        }
        const found = find(item.children || [], [...ancestors, item])
        if (found) return found
      }
      return null
    }
    const match = find(parent.children || [])
    if (match) return match
  }
  return null
}

function inferMallCatalog(rootName) {
  const normalized = cleanCategoryName(rootName)
  const scope = ['合作设备', '合作家具'].includes(normalized) ? 'partner' : 'own'
  const productType = normalized.includes('家具')
    ? 'furniture'
    : normalized.includes('设备') || normalized.includes('系统')
      ? 'multimedia'
      : normalized.includes('软件')
        ? 'software'
        : 'other'
  const parent = (mallCatalogs.value || []).find(item => item.product_scope === scope)
  if (!parent) return null
  const second = (parent.children || []).find(item => item.product_type === productType) || parent.children?.[0]
  const leaf = second?.children?.find(item => item.status !== 'inactive') || second
  return leaf ? { parent, child: leaf } : null
}

function syncCategoryName(value, option = {}) {
  form.target_category_id = value || null
  const selected = option.fourth || option.third || option.second || option.root || null
  form.category = selected?.name || ''
  const root = option.root || findCategoryPath(categories.value, value)[0]
  if (!root) {
    form.target_mall_catalog_id = null
    selectedTargetCatalogParent.value = null
    return
  }
  const inferred = inferMallCatalog(root?.name)
  form.target_mall_catalog_id = inferred?.child?.id || null
  selectedTargetCatalogParent.value = inferred?.parent || null
  applyTargetCatalogDefaults(selectedTargetCatalogParent.value)
}

function applyTargetCatalogDefaults(parent = null) {
  const targetParent = parent || findTargetCatalog()?.parent
  if (targetParent?.product_scope === 'own') {
    form.brand = defaultOwnBrand
    removePartnerTag()
  } else if (targetParent?.product_scope === 'partner') {
    ensurePartnerTag()
    if (isMaijieBrand(form.brand)) form.brand = ''
  }
}

async function openAddCategory(parent, level) {
  if (![3, 4].includes(level)) {
    ElMessage.warning('请选择二级分类或产品系列作为上级分类')
    return
  }
  if (!parent?.id) {
    ElMessage.warning('请先选择上级分类')
    return
  }
  const label = level === 4 ? '子分类' : '三级分类'
  try {
    const { value } = await ElMessageBox.prompt(
      `将在“${parent.name}”下新增${label}`,
      `新增${label}`,
      {
        confirmButtonText: '新增',
        cancelButtonText: '取消',
        inputPlaceholder: `请输入${label}名称`,
        inputValidator: value => String(value || '').trim() ? true : '请输入分类名称',
        inputErrorMessage: '请输入分类名称',
        beforeClose: createUnsavedPromptBeforeClose({
          message: `当前填写的${label}名称尚未提交，退出后将不会保留。`,
        }),
      },
    )
    const res = await api.post('/categories', {
      name: String(value || '').trim(),
      parent_id: parent.id,
      pending: true,
    })
    await loadProductCategories()
    const path = findCategoryPath(categories.value, res.data?.id)
    syncCategoryName(res.data?.id, {
      root: path[0] || (level === 2 ? parent : null),
      second: path[1] || (level === 3 ? parent : res.data),
      third: path[2] || (level === 3 ? res.data : null),
      fourth: path[3] || (level === 4 ? res.data : null),
      level,
    })
    ElMessage.success(`${label}已新增`)
  } catch (error) {
    // Axios displays API/network errors globally; only cancellation needs to
    // be handled here so the prompt can close silently.
    if (error === 'cancel' || error === 'close') return
  }
}

function openAddThirdCategory(parent) {
  return openAddCategory(parent, 3)
}

function legacySpecsToScheme(value) {
  if (!value) return ''
  try {
    const parsed = JSON.parse(value)
    if (Array.isArray(parsed)) {
      return parsed.map((item, index) => {
        if (item && typeof item === 'object') return `${item.key || item.name || `参数 ${index + 1}`}：${item.value || ''}`
        return String(item ?? '')
      }).filter(Boolean).join('\n')
    }
    if (parsed && typeof parsed === 'object') {
      return Object.entries(parsed).map(([key, val]) => `${key}：${String(val ?? '')}`).join('\n')
    }
  } catch {}
  return String(value).trim()
}

function parseParameterDraft(value, legacySpecs = '') {
  const rows = Array.isArray(value) ? value : []
  const normalized = rows.map(row => ({
    scheme: String(row?.scheme || '').trim(),
    tender: String(row?.tender || '').trim(),
    bid: String(row?.bid || '').trim(),
  })).filter(row => row.scheme || row.tender || row.bid)
  if (normalized.length) {
    return {
      scheme: normalized.map(row => row.scheme).filter(Boolean).join('\n'),
      tender: normalized.map(row => row.tender).filter(Boolean).join('\n'),
      bid: normalized.map(row => row.bid).filter(Boolean).join('\n'),
    }
  }
  return { scheme: legacySpecsToScheme(legacySpecs), tender: '', bid: '' }
}

function parametersToPayload() {
  const columns = {
    scheme: splitParameterItems(parameterDraft.scheme),
    tender: splitParameterItems(parameterDraft.tender),
    bid: splitParameterItems(parameterDraft.bid),
  }
  const rowCount = Math.max(columns.scheme.length, columns.tender.length, columns.bid.length)
  return Array.from({ length: rowCount }, (_, index) => ({
    id: String(index + 1),
    scheme: columns.scheme[index] || '',
    tender: columns.tender[index] || '',
    bid: columns.bid[index] || '',
  }))
}

function parseImages(val) {
  if (Array.isArray(val)) return val.filter(Boolean)
  if (!val) return []
  const text = String(val)
  if (text.startsWith('[')) {
    try {
      return JSON.parse(text)
    } catch {
      return []
    }
  }
  return [text]
}

function isFileDrag(event) {
  const types = Array.from(event?.dataTransfer?.types || [])
  return types.includes('Files') || types.includes('file')
}

function onImageSectionDragEnter(event) {
  if (isFileDrag(event)) imageSectionDragging.value = true
}

function onImageSectionDragOver(event) {
  if (isFileDrag(event)) imageSectionDragging.value = true
}

function onImageSectionDragLeave(event) {
  if (!event.currentTarget?.contains?.(event.relatedTarget)) imageSectionDragging.value = false
}

function onImageSectionDrop(event) {
  imageSectionDragging.value = false
  if (isFileDrag(event)) onImageFiles(event.dataTransfer?.files)
}

function clipboardImageFiles(event) {
  const clipboard = event?.clipboardData
  if (!clipboard) return []
  const directFiles = Array.from(clipboard.files || [])
  if (directFiles.length) return directFiles
  return Array.from(clipboard.items || [])
    .filter(item => item.kind === 'file')
    .map(item => item.getAsFile?.())
    .filter(Boolean)
}

function onPagePaste(event) {
  const target = event.target
  const targetElement = target instanceof Element ? target : null
  if (targetElement?.closest('input, textarea, [contenteditable="true"]')) return
  if (targetElement?.closest('.file-drop-zone')) return
  const files = clipboardImageFiles(event)
  if (!files.some(file => String(file?.type || '').toLowerCase().startsWith('image/'))) return
  event.preventDefault()
  onImageFiles(files)
}

function tempProductsPath(extraQuery = {}) {
  if (localProductMode.value) return localProductListPath.value
  if (!pickMode.value) {
    const q = new URLSearchParams()
    for (const key of ['scope', 'q', 'status', 'category1', 'category2', 'category3', 'category4']) {
      if (route.query[key]) q.set(key, route.query[key])
    }
    for (const [key, value] of Object.entries(extraQuery)) {
      if (value !== undefined && value !== null && value !== '') q.set(key, value)
    }
    const query = q.toString()
    return query ? `/temp-products?${query}` : '/temp-products'
  }
  const q = new URLSearchParams()
  q.set('pick', '1')
  q.set('solution_id', route.query.solution_id)
  q.set('room', route.query.room || '')
  q.set('opportunity_id', route.query.opportunity_id || '')
  q.set('project_scope', projectScope.value)
  return `/temp-products?${q.toString()}`
}

function backToSolution() {
  const oppId = route.query.opportunity_id
  const solId = route.query.solution_id
  if (oppId && solId) {
    router.push({
      path: `/opportunity/${oppId}/solution/${solId}`,
      query: { project_scope: projectScope.value },
    })
  } else {
    router.push('/projects')
  }
}

function targetClassroomPayload() {
  const room = String(route.query.room || '未分组')
  return room === '未分组' ? null : room
}

async function cancelEdit() {
  if (!(await confirmDiscard())) return
  markEditClean()
  if (props.embedded) {
    emit('cancel-request')
    return
  }
  router.push(tempProductsPath())
}

function tempSnapshot(product, payload) {
  const images = parseImages(payload.image_url)
  return {
    name: product.name || payload.name,
    full_name: product.full_name || payload.full_name || '',
    kingdee_code: product.kingdee_code || payload.kingdee_code || '',
    lifecycle: product.lifecycle || payload.lifecycle || '',
    packaging_method: product.packaging_method || payload.packaging_method || '',
    configuration_info: product.configuration_info || payload.configuration_info || '',
    package_size: normalizeTempProductPackageSize(product.package_size || payload.package_size),
    gross_weight: normalizeTempProductGrossWeight(product.gross_weight ?? payload.gross_weight),
    optional_product_archive_ids: normalizeOptionalProductArchiveIds(
      product.optional_product_archive_ids || payload.optional_product_archive_ids,
    ),
    sku: product.sku || payload.sku || '',
    model: product.model || payload.model || '',
    brand: product.brand || payload.brand || '',
    category: product.category || payload.category || '',
    temp_product_type: product.product_type ?? payload.product_type ?? '',
    category_path: Array.isArray(product.category_path) ? [...product.category_path] : [],
    primary_category_name: product.primary_category_name || '',
    target_category_id: product.target_category_id || payload.target_category_id || null,
    target_mall_catalog_id: product.target_mall_catalog_id || payload.target_mall_catalog_id || null,
    unit: product.unit || payload.unit || '台',
    guide_price: product.guide_price ?? payload.guide_price ?? 0,
    cost_price: product.cost_price ?? payload.cost_price ?? 0,
    tags: product.tags || payload.tags || '',
    usage_guide: product.usage_guide || payload.usage_guide || '',
    description: product.description || payload.description || '',
    specs: product.specs || payload.specs || '',
    archive_parameters: Array.isArray(product.archive_parameters) ? product.archive_parameters : (payload.archive_parameters || []),
    attrs: product.attrs || payload.attrs || '',
    image_url: images[0] || '',
    temp_product_id: product.id,
    converted_product_id: product.converted_product_id || null,
  }
}

async function addCreatedToSolution(product, payload) {
  if (isHistoryPick.value) return
  await api.post('/solution-items', {
    solution_id: Number(route.query.solution_id),
    quantity: 1,
    unit_price: product.guide_price ?? payload.guide_price ?? 0,
    discount: 1.0,
    cost_price: product.cost_price ?? payload.cost_price ?? 0,
    classroom_type: targetClassroomPayload(),
    snapshot_json: tempSnapshot(product, payload),
  })
}

async function onImageFiles(files) {
  for (const file of files || []) {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('product_id', 0)
    try {
      const res = await api.post('/upload/product-image', fd)
      form.images.push(res.data.url)
    } catch {
      ElMessage.error(`图片「${file.name}」上传失败`)
    }
  }
  if (files?.length) ElMessage.success('图片上传成功')
}

async function handleSave(afterSave = 'list') {
  if (isHistoryPick.value) {
    ElMessage.info('历史项目不支持新建内容，请在售前项目中处理')
    return
  }
  applyTargetCatalogDefaults()
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  const normalizedBrand = String(form.brand || '').trim()
  if (!localProductMode.value && form.category && !form.target_category_id) {
    ElMessage.warning('旧分类无法对应产品档案，请重新选择产品分类')
    return
  }
  if (!localProductMode.value && form.target_category_id && !findCategoryPath(categories.value, form.target_category_id).length) {
    ElMessage.warning('当前分类已失效，请重新选择产品分类')
    return
  }
  const payload = {
    name: form.name.trim(),
    full_name: form.full_name?.trim() || '',
    kingdee_code: form.kingdee_code?.trim() || '',
    lifecycle: form.lifecycle || '',
    packaging_method: form.packaging_method?.trim() || '',
    configuration_info: form.configuration_info?.trim() || '',
    package_size: normalizeTempProductPackageSize(form.package_size),
    gross_weight: normalizeTempProductGrossWeight(form.gross_weight),
    optional_product_archive_ids: normalizeOptionalProductArchiveIds(form.optional_product_archive_ids),
    sku: form.sku || '',
    model: form.model || '',
    brand: normalizedBrand,
    category: form.category || '',
    ...(!localProductMode.value ? { product_type: form.product_type.trim() } : {}),
    target_category_id: form.target_category_id || null,
    target_mall_catalog_id: form.target_mall_catalog_id || null,
    unit: form.unit || '台',
    guide_price: form.guide_price,
    ...(canEditA1.value ? { cost_price: form.cost_price } : {}),
    tags: form.tags || '',
    usage_guide: form.usage_guide || '',
    description: form.description || '',
    specs: form.specs || '',
    archive_parameters: parametersToPayload(),
    image_url: JSON.stringify(form.images),
  }
  // The shared editor also powers local discount/custom products. Their endpoints
  // intentionally does not own the temporary-product archive fields; omit
  // hidden empty values so editing a discount row cannot erase an existing
  // lifecycle or future archive metadata.
  if (localProductMode.value) {
    delete payload.lifecycle
    delete payload.package_size
    delete payload.gross_weight
    delete payload.optional_product_archive_ids
  }
  if (afterSave === 'submit') {
    const categoryPath = findCategoryPath(categories.value, form.target_category_id).map(item => item.name)
    const missing = missingTempProductReviewFields({ ...payload, category_path: categoryPath })
    if (missing.length) {
      advancedOpen.value = true
      await nextTick()
      await ElMessageBox.alert(
        `提交审核前需要补齐：${missing.join('、')}`,
        '商品资料未完整',
        { confirmButtonText: '继续完善', type: 'warning' },
      )
      return
    }
  }
  saving.value = true
  try {
    if (localProductMode.value) {
      const response = isEdit.value
        ? await api.put(`${localProductEndpoint.value}/${effectiveProductId.value}`, payload)
        : await api.post(localProductEndpoint.value, payload)
      ElMessage.success(response.message || `${localProductLabel.value}已保存`)
      markEditClean()
      router.push(localProductListPath.value)
      return
    }
    if (isEdit.value) {
      const saveRes = await api.put(`/temp-products/${effectiveProductId.value}`, payload)
      let savedProduct = saveRes.data
      if (afterSave === 'submit') {
        const submitRes = await api.post(`/temp-products/${effectiveProductId.value}/conversion-request`, {
          note: '业务侧提交审核',
          target_category_id: form.target_category_id || undefined,
          target_mall_catalog_id: form.target_mall_catalog_id || undefined,
        })
        savedProduct = submitRes.data || savedProduct
        ElMessage.success(submitRes.message || '已提交转正式审批')
        markEditClean()
        if (props.embedded) {
          emit('saved', savedProduct)
          return
        }
        router.push(tempProductsPath({ conversion_status: 'pending' }))
        return
      }
      ElMessage.success('保存成功')
      markEditClean()
      if (props.embedded) {
        emit('saved', savedProduct)
        return
      }
      router.push(tempProductsPath())
    } else {
      const res = await api.post('/temp-products', payload)
      const created = res.data || {}
      if (afterSave === 'submit') {
        const submitRes = await api.post(`/temp-products/${created.id}/conversion-request`, {
          note: '业务侧提交审核',
          target_category_id: form.target_category_id || undefined,
          target_mall_catalog_id: form.target_mall_catalog_id || undefined,
        })
        ElMessage.success(submitRes.message || '已提交转正式审批')
        markEditClean()
        if (props.embedded) {
          emit('saved', submitRes.data || created)
          return
        }
        router.push(tempProductsPath({ conversion_status: 'pending' }))
        return
      }
      if (props.embedded) {
        markEditClean()
        emit('saved', created)
        return
      }
      if (pickMode.value) {
        await addCreatedToSolution(created, payload)
        ElMessage.success('已录入临时产品并加入当前教室')
        markEditClean()
        router.push(tempProductsPath())
        return
      }
      ElMessage.success('已保存临时产品')
      markEditClean()
      router.push(tempProductsPath())
    }
  } finally {
    saving.value = false
  }
}

async function loadProduct() {
  if (!isEdit.value) return
  loading.value = true
  try {
    resetForm()
    const res = await api.get(localProductMode.value ? `${localProductEndpoint.value}/${effectiveProductId.value}` : `/temp-products/${effectiveProductId.value}`)
    const p = res.data
    if (!p) return
    Object.assign(form, {
      name: p.name || '',
      full_name: localProductMode.value ? (p.full_name || p.name || '') : (p.full_name || ''),
      kingdee_code: p.kingdee_code || '',
      lifecycle: p.lifecycle || '',
      packaging_method: p.packaging_method || '',
      configuration_info: p.configuration_info || '',
      package_size: packageSizeForForm(p.package_size),
      gross_weight: normalizeTempProductGrossWeight(p.gross_weight) === '' ? null : Number(p.gross_weight),
      optional_product_archive_ids: tempProductOptionalArchiveIds(p),
      sku: p.sku || '',
      category: p.category_name || p.category || '',
      product_type: p.product_type || '',
      target_category_id: p.target_category_id || p.category_id || null,
      target_mall_catalog_id: p.target_mall_catalog_id || p.mall_catalog_id || null,
      unit: p.unit || '台',
      brand: p.brand || '',
      model: p.model || '',
      guide_price: p.guide_price,
      cost_price: p.cost_price,
      tags: p.tags || '',
      usage_guide: p.usage_guide || '',
      description: p.description || '',
      specs: p.specs || '',
      images: parseImages(p.image_urls || p.image_url),
    })
    if (!localProductMode.value && form.target_category_id) {
      const path = findCategoryPath(categories.value, form.target_category_id)
      syncCategoryName(form.target_category_id, {
        root: path[0] || null,
        second: path[1] || null,
        third: path[2] || (path.length === 2 ? path[1] : null),
        fourth: path[3] || null,
        level: path.length,
      })
    } else if (!localProductMode.value && form.category) {
      const matched = findCategoryByName(categories.value, form.category)
      if (matched) {
        const path = findCategoryPath(categories.value, matched.id)
        syncCategoryName(matched.id, {
          root: path[0] || null,
          second: path[1] || null,
          third: path[2] || (path.length === 2 ? path[1] : null),
          fourth: path[3] || null,
          level: path.length,
        })
      }
    }
    applyTargetCatalogDefaults()
    Object.assign(parameterDraft, parseParameterDraft(p.archive_parameters, p.specs))
    await nextTick()
    markEditClean()
  } finally {
    loading.value = false
  }
}

function handleBeforeUnload(event) {
  if (!hasUnsavedChanges.value) return
  event.preventDefault()
  event.returnValue = ''
}

onBeforeRouteLeave(async (_to, _from, next) => {
  const allowed = await confirmDiscard()
  if (allowed) markEditClean()
  next(allowed)
})

onMounted(async () => {
  window.addEventListener('beforeunload', handleBeforeUnload)
  window.addEventListener('paste', onPagePaste, true)
  if (!localProductMode.value) await Promise.all([loadCategories(), loadOptionalProducts()])
  if (!isEdit.value) {
    applyInitialData(props.initialData)
    if (!form.name && route.query.name) form.name = String(route.query.name)
  }
  if (route.query.submit === '1') {
    advancedOpen.value = true
  }
  await loadProduct()
  if (!isEdit.value) {
    await nextTick()
    markEditClean()
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', handleBeforeUnload)
  window.removeEventListener('paste', onPagePaste, true)
})

</script>

<style scoped>
.temp-edit {
  width: 100%;
  min-height: 100%;
  max-width: 1180px;
  margin: 0 auto;
  --accent: #2563eb;
  --accent-dark: #1d4ed8;
  --accent-soft: #eff6ff;
  --accent-border: #e2e8f0;
  --text-main: #111827;
  --text-sub: #64748b;
  --shadow: 0 10px 28px rgba(15, 23, 42, 0.05);
}

.temp-edit.embedded {
  min-height: 0;
  max-width: none;
  background: #f1f5f9;
}

.temp-edit.embedded .page-head {
  position: sticky;
  top: 0;
  z-index: 4;
  margin: 0 0 12px;
  border-top: 0;
  border-right: 0;
  border-left: 0;
  border-radius: 0;
  box-shadow: 0 6px 16px rgba(15, 23, 42, 0.05);
}

.temp-edit.embedded .edit-form {
  padding: 0 18px 22px;
}

.page-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  padding: 14px 18px;
  margin-bottom: 14px;
  background: #fff;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  box-shadow: 0 3px 12px rgba(15, 23, 42, 0.04);
}

.eyebrow {
  color: var(--accent);
  font-size: 12px;
  font-weight: 900;
  margin-bottom: 6px;
}

.page-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  color: var(--text-main);
  font-size: 20px;
  font-weight: 900;
}

.page-subtitle {
  margin-top: 7px;
  color: var(--text-sub);
  font-size: 13px;
  font-weight: 700;
}

.head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.head-actions .el-button {
  border-radius: 7px;
  font-weight: 800;
}

.head-actions .el-button--primary {
  background: var(--accent);
  border-color: var(--accent);
}

.edit-form {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 14px;
}

.edit-form.quick-form {
  max-width: 860px;
  margin: 0 auto;
}

.form-section {
  position: relative;
  padding: 16px;
  background: #fff;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.035);
}

.media-parameter-section {
  transition: border-color .16s, background .16s, box-shadow .16s;
}

.media-parameter-section.is-image-dragging {
  border-color: #2563eb;
  background: #f4f8ff;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, .12), 0 8px 24px rgba(37, 99, 235, .1);
}

.media-drop-overlay {
  position: absolute;
  z-index: 10;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  gap: 7px;
  border-radius: 8px;
  color: #1d4ed8;
  background: rgba(239, 246, 255, .9);
  pointer-events: none;
}

.media-drop-overlay strong {
  font-size: 17px;
  font-weight: 900;
}

.media-drop-overlay span {
  color: #64748b;
  font-size: 12px;
  font-weight: 700;
}

.quick-form .main-section {
  padding: 18px;
  border-color: var(--accent-border);
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.035);
}

.section-title {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 12px;
  margin-bottom: 16px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--accent-border);
}

.section-title h3 {
  margin: 0;
  color: var(--text-main);
  font-size: 16px;
  font-weight: 900;
}

.section-title span {
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 700;
}

.unit-picks {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 8px;
}

.unit-picks button {
  height: 24px;
  min-width: 38px;
  padding: 0 9px;
  border: 1px solid #e2e8f0;
  border-radius: 999px;
  background: #fff;
  color: #64748b;
  font-size: 12px;
  font-weight: 800;
  cursor: pointer;
  transition: all 0.18s;
}

.unit-picks button:hover,
.unit-picks button.on {
  color: #fff;
  border-color: var(--accent);
  background: var(--accent);
}

.quick-toggle-section {
  display: flex;
  justify-content: center;
}

.quick-toggle {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 13px 15px;
  border: 1px dashed var(--accent-border);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.82);
  color: var(--text-main);
  cursor: pointer;
  transition: all 0.18s;
}

.quick-toggle:hover,
.quick-toggle.open {
  border-color: #dbeafe;
  background: var(--accent-soft);
}

.quick-toggle span {
  display: grid;
  gap: 3px;
  text-align: left;
}

.quick-toggle strong {
  color: var(--accent-dark);
  font-size: 14px;
  font-weight: 900;
}

.quick-toggle small {
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 700;
}

.quick-toggle em {
  flex-shrink: 0;
  padding: 5px 10px;
  border-radius: 999px;
  background: #fff;
  color: var(--accent);
  font-size: 12px;
  font-style: normal;
  font-weight: 900;
}

.edit-form :deep(.el-form-item__label) {
  color: #334155;
  font-weight: 800;
}

.edit-form :deep(.el-input__wrapper),
.edit-form :deep(.el-textarea__inner),
.edit-form :deep(.el-input-number .el-input__wrapper) {
  border-radius: 8px;
  box-shadow: 0 0 0 1px #e2e8f0 inset;
}

.edit-form :deep(.el-input-number) {
  width: 100%;
}

.edit-form :deep(.el-select) {
  width: 100%;
}

.package-size-editor {
  display: grid;
  width: 100%;
  grid-template-columns: repeat(3, minmax(0, 1fr)) minmax(118px, .8fr);
  gap: 8px;
}

.package-size-editor label,
.package-volume {
  position: relative;
  display: grid;
  min-width: 0;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  overflow: hidden;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
}

.package-size-editor label > span,
.package-volume > span {
  padding-left: 10px;
  color: #64748b;
  font-size: 12px;
  font-weight: 700;
}

.package-size-editor label > em,
.package-volume > em {
  padding-right: 10px;
  color: #94a3b8;
  font-size: 11px;
  font-style: normal;
  font-weight: 700;
}

.package-size-editor :deep(.el-input-number .el-input__wrapper) {
  padding: 0 5px;
  box-shadow: none;
}

.package-volume {
  background: #f8fafc;
}

.package-volume strong {
  min-width: 0;
  padding: 0 6px;
  overflow: hidden;
  color: #334155;
  font-size: 13px;
  text-align: right;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.gross-weight-editor {
  display: flex;
  width: 100%;
  align-items: center;
  overflow: hidden;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
}

.gross-weight-editor :deep(.el-input-number .el-input__wrapper) {
  box-shadow: none;
}

.gross-weight-editor > span {
  padding-right: 12px;
  color: #94a3b8;
  font-size: 11px;
  font-weight: 700;
}

.optional-product-field {
  display: grid;
  width: 100%;
  gap: 9px;
}

.optional-product-trigger {
  display: grid;
  width: 100%;
  min-height: 60px;
  grid-template-columns: 38px minmax(0, 1fr) auto;
  align-items: center;
  gap: 10px;
  border: 1px solid #dbe4ee;
  border-radius: 8px;
  padding: 9px 12px;
  color: #334155;
  background: #fff;
  text-align: left;
  cursor: pointer;
  transition: border-color .16s ease, background .16s ease, box-shadow .16s ease;
}

.optional-product-trigger:hover,
.optional-product-trigger:focus-visible {
  border-color: #93c5fd;
  background: #f8fbff;
  box-shadow: 0 0 0 2px rgba(37, 99, 235, .08);
  outline: none;
}

.optional-product-trigger-icon {
  display: grid;
  width: 38px;
  height: 38px;
  place-items: center;
  border-radius: 8px;
  color: #2563eb;
  background: #eff6ff;
}

.optional-product-trigger > span:nth-child(2) {
  display: grid;
  min-width: 0;
  gap: 3px;
}

.optional-product-trigger strong {
  color: #172033;
  font-size: 14px;
  font-weight: 700;
}

.optional-product-trigger small {
  overflow: hidden;
  color: #64748b;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.optional-product-trigger em {
  color: #2563eb;
  font-size: 12px;
  font-style: normal;
  font-weight: 700;
}

.optional-product-selected-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 7px;
}

.optional-product-selected-row {
  display: flex;
  min-width: 0;
  min-height: 36px;
  align-items: center;
  gap: 8px;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
  padding: 5px 6px 5px 10px;
  background: #f8fafc;
}

.optional-product-selected-row > span {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  color: #334155;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.optional-product-selected-row button {
  display: grid;
  width: 26px;
  height: 26px;
  flex: 0 0 26px;
  place-items: center;
  border: 0;
  border-radius: 6px;
  color: #64748b;
  background: transparent;
  cursor: pointer;
}

.optional-product-selected-row button:hover {
  color: #dc2626;
  background: #fee2e2;
}

.category-help {
  margin-top: 6px;
  color: #64748b;
  font-size: 12px;
  line-height: 1.5;
}

.img-gallery {
  display: flex;
  align-items: stretch;
  flex-wrap: wrap;
  gap: 12px;
}

.img-card {
  width: 104px;
  height: 104px;
  position: relative;
  overflow: hidden;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
}

.img-thumb {
  width: 100%;
  height: 100%;
}

.img-err {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #94a3b8;
}

.img-del {
  position: absolute;
  top: 4px;
  right: 4px;
}

.img-add {
  display: flex;
  flex-direction: column;
  width: 142px;
  height: 142px;
  align-items: center;
  justify-content: center;
  gap: 7px;
  color: var(--accent);
  border: 1px dashed #93c5fd;
  border-radius: 12px;
  background: #f8fbff;
  cursor: pointer;
  transition: border-color .18s, background .18s, transform .18s;
}

.img-add :deep(.el-icon) {
  display: inline-flex;
  width: 42px;
  height: 42px;
  align-items: center;
  justify-content: center;
  border-radius: 12px;
  color: #2563eb;
  background: #dbeafe;
}

.img-add :deep(small) {
  color: #64748b;
  font-size: 10px;
}

.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding: 16px 0 4px;
}

.form-actions :deep(.el-button) {
  min-width: 122px;
  border-radius: 7px;
  font-weight: 800;
}

.img-add:hover {
  border-color: var(--accent);
  background: #eaf3ff;
  transform: translateY(-1px);
}

.img-add span {
  color: #1d4ed8;
  font-size: 13px;
  font-weight: 900;
}

.parameter-editor {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  width: 100%;
}

.parameter-editor label {
  display: grid;
  min-width: 0;
  gap: 8px;
}

.parameter-editor label > span {
  color: #315d84;
  font-size: 13px;
  font-weight: 900;
}

.parameter-editor :deep(.el-textarea__inner) {
  min-height: 330px !important;
  height: 330px !important;
  padding: 13px 14px;
  border: 1px solid #dbe7f3;
  border-radius: 9px;
  color: #334155;
  background: #fff;
  line-height: 1.65;
  resize: vertical;
  transition: border-color .18s;
}

.parameter-editor :deep(.el-textarea__inner:focus) {
  border-color: #60a5fa;
}

.parameter-format-help {
  margin: 9px 0 0;
  color: #7b8da3;
  font-size: 11px;
  line-height: 1.6;
}

@media (max-width: 720px) {
  .page-head {
    align-items: stretch;
    flex-direction: column;
  }

  .section-title {
    align-items: flex-start;
    flex-direction: column;
  }

  .parameter-editor {
    grid-template-columns: 1fr;
  }

  .package-size-editor {
    grid-template-columns: 1fr;
  }

  .optional-product-selected-list {
    grid-template-columns: 1fr;
  }

  .parameter-editor :deep(.el-textarea__inner) {
    min-height: 240px !important;
    height: 240px !important;
  }
}
@media (max-width: 720px) { .desktop-product-type { display: none; } }
</style>
