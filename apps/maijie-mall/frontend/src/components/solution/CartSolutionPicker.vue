<script setup>
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { PictureFilled } from '@element-plus/icons-vue'
import api from '../../api'
import { displayCategoryPath, useDesktopCategoryControls } from '../../utils/categoryDesktop'
import { normalizeProductQuantity } from '../../utils/productQuantity'

const props = defineProps({
  active: { type: Boolean, default: false },
  roomName: { type: String, required: true },
  productBusiness: { type: Boolean, default: false },
  hideFooter: { type: Boolean, default: false },
  sessionKey: { type: Number, default: 0 },
})
const emit = defineEmits(['confirm', 'browseMall', 'selection-change'])

const desktopCategories = useDesktopCategoryControls()
const loading = shallowRef(false)
const cartItems = ref([])
const selectedIds = ref([])
const imageObjectUrls = new Set()
const selectedItems = computed(() => cartItems.value.filter(item => selectedIds.value.includes(item.id)))
const selectedQuantity = computed(() => selectedItems.value.reduce((sum, item) => sum + (Number(item.quantity) || 0), 0))
const selectedAmount = computed(() => selectedItems.value.reduce((sum, item) => sum + itemDisplaySubtotal(item), 0))

watch(() => props.active, isActive => {
  if (isActive && !cartItems.value.length) loadCart()
})

async function loadCart() {
  loading.value = true
  try {
    const res = await api.get('/cart-items')
    const rows = Array.isArray(res.data?.items) ? res.data.items : []
    cartItems.value = await Promise.all(rows.map(hydrateCartItem))
    selectedIds.value = cartItems.value.filter(item => item.selected).map(item => item.id)
    emit('selection-change', selectedItems.value)
  } finally {
    loading.value = false
  }
}

watch(selectedIds, () => emit('selection-change', selectedItems.value))

watch(() => props.sessionKey, () => {
  revokeImageObjectUrls()
  cartItems.value = []
  selectedIds.value = []
  emit('selection-change', [])
  if (props.active) loadCart()
})

function confirmSelected() {
  if (!selectedItems.value.length) {
    ElMessage.warning('请先勾选购物车商品')
    return
  }
  emit('confirm', selectedItems.value)
}

function formatPrice(value) {
  return Number(value || 0).toLocaleString('zh-CN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })
}

function mediaUrl(value) {
  const text = String(value || '').trim()
  if (!text) return ''
  // Older cart snapshots used the development-only /media prefix. The mall
  // gateway serves the same files from its protected media prefix.
  if (text.startsWith('/media/')) return `/maijie-mall-media/${text.slice('/media/'.length)}`
  return text
}

function firstImage(value) {
  if (Array.isArray(value)) {
    const first = value.find(item => typeof item === 'string' ? item : item?.url || item?.preview_url)
    return mediaUrl(typeof first === 'string' ? first : first?.preview_url || first?.url)
  }
  if (value && typeof value === 'object') return mediaUrl(value.preview_url || value.url)
  const text = String(value || '').trim()
  if (!text) return ''
  if (text.startsWith('[')) {
    try { return firstImage(JSON.parse(text)) } catch { return '' }
  }
  return mediaUrl(text)
}

function snapshotOf(item) {
  const parseRecord = value => {
    if (value && typeof value === 'object' && !Array.isArray(value)) return value
    if (typeof value === 'string') {
      try {
        const parsed = JSON.parse(value)
        return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {}
      } catch { return {} }
    }
    return {}
  }
  const nested = parseRecord(item?.product_snapshot || item?.snapshot)
  const product = parseRecord(item?.product)
  return {
    ...product,
    ...nested,
    ...parseRecord(item?.snapshot_json),
  }
}

function itemImage(item) {
  const snapshot = snapshotOf(item)
  return firstImage(
    snapshot.image_url
      || snapshot.image_preview_url
      || snapshot.image_urls
      || snapshot.images
      || snapshot.media
      || item?.image_url
      || item?.image_urls,
  )
}

function itemShortName(item) {
  const snapshot = snapshotOf(item)
  const candidates = [
    item?.product_short_name,
    snapshot.short_name,
    item?.short_name,
    item?.product_name,
    snapshot.name,
    snapshot.product_name,
    item?.product?.name,
    snapshot.full_name,
  ]
  return candidates.reduce((result, value) => {
    if (result) return result
    const text = String(value ?? '').trim()
    return text || result
  }, '') || '--'
}

function itemInfoRows(item) {
  const snapshot = snapshotOf(item)
  const model = item?.product_model || snapshot.model
  const brand = item?.product_brand || snapshot.brand
  const category = Array.isArray(snapshot.category_path)
    ? (desktopCategories.value ? displayCategoryPath(snapshot.category_path) : snapshot.category_path).filter(Boolean).join(' / ')
    : snapshot.category_name
  return [
    model ? ['型号', model] : null,
    brand ? ['品牌', brand] : null,
    category ? ['分类', category] : null,
    snapshot.option_summary ? ['选购', snapshot.option_summary] : null,
  ].filter(Boolean)
}

function itemSubtotal(item) {
  const quantity = Number(item?.quantity) || 0
  const unitPrice = Number(item?.unit_price ?? item?.price ?? snapshotOf(item).guide_price) || 0
  const subtotal = Number(item?.subtotal)
  return Number.isFinite(subtotal) ? subtotal : unitPrice * quantity
}

function itemDisplaySubtotal(item) {
  const subtotal = Number(item?.display_subtotal)
  if (Number.isFinite(subtotal)) return subtotal
  const quantity = Number(item?.quantity) || 0
  const unitPrice = Number(item?.display_price ?? item?.unit_price ?? item?.price ?? snapshotOf(item).guide_price) || 0
  return unitPrice * quantity
}

function normalizeCartItem(item) {
  const snapshot = snapshotOf(item)
  const shortName = itemShortName(item)
  const quantity = normalizeProductQuantity(item?.quantity)
  const unitPrice = Number(item?.unit_price ?? item?.price ?? snapshot.guide_price) || 0
  const normalized = {
    ...item,
    quantity,
    product_short_name: shortName,
    product_name: shortName,
    unit_price: unitPrice,
    display_price: item?.display_price,
    display_subtotal: item?.display_subtotal,
    subtotal: itemSubtotal({ ...item, quantity, unit_price: unitPrice }),
    snapshot_json: {
      ...snapshot,
      image_url: itemImage(item) || snapshot.image_url || '',
    },
  }
  normalized.image_url = itemImage(normalized)
  return normalized
}

function revokeImageObjectUrls() {
  imageObjectUrls.forEach(url => URL.revokeObjectURL(url))
  imageObjectUrls.clear()
}

async function loadProtectedImage(url) {
  const source = String(url || '').trim()
  if (!source || source.startsWith('blob:') || source.startsWith('data:')) return source
  try {
    // Product archive and mall media endpoints are protected. Fetching them
    // through the authenticated API client lets the browser render the blob
    // without exposing an unauthenticated image URL to <img>.
    const apiPrefix = '/api/maijie-mall'
    const requestPath = source.startsWith(apiPrefix)
      ? source.slice(apiPrefix.length) || '/'
      : source
    const blob = await api.get(requestPath, { responseType: 'blob' })
    if (!(blob instanceof Blob) || !String(blob.type || '').startsWith('image/')) return source
    const objectUrl = URL.createObjectURL(blob)
    imageObjectUrls.add(objectUrl)
    return objectUrl
  } catch {
    return source
  }
}

async function hydrateCartItem(rawItem) {
  let item = normalizeCartItem(rawItem)
  const productId = Number(item?.product_id || item?.product?.id || 0)
  if (productId && !item.snapshot_json?.custom_option_product) {
    try {
      const response = await api.get(`/products/${productId}`)
      const product = response.data || response
      item = normalizeCartItem({
        ...item,
        product,
        short_name: product?.short_name || product?.name || item.short_name,
        product_short_name: product?.short_name || product?.name || item.product_short_name,
        product_name: item.product_name || product?.name,
        product_full_name: item.product_full_name || product?.full_name,
        product_model: item.product_model || product?.model,
        product_brand: item.product_brand || product?.brand,
        unit_price: item.unit_price ?? product?.guide_price,
        image_url: item.image_url || product?.image_url,
      })
    } catch {
      // Keep the cart row usable even if a stale product was removed.
    }
  }
  const sourceImage = itemImage(item)
  if (sourceImage) {
    const displayImage = await loadProtectedImage(sourceImage)
    item = { ...item, image_url: displayImage, snapshot_json: { ...item.snapshot_json, image_url: displayImage } }
  }
  return item
}

onBeforeUnmount(revokeImageObjectUrls)

</script>

<template>
  <div class="cart-solution-panel">
    <div class="cart-picker-summary">
      <span>已选 {{ selectedItems.length }} 项 / {{ selectedQuantity }} 件</span>
      <strong>¥{{ formatPrice(selectedAmount) }}</strong>
    </div>

    <div v-loading="loading" class="cart-picker-body">
      <el-checkbox-group v-if="cartItems.length" v-model="selectedIds" class="cart-picker-list">
        <label v-for="item in cartItems" :key="item.id" class="cart-picker-row">
          <el-checkbox :value="item.id" />
          <div class="cart-picker-image">
            <el-image v-if="itemImage(item)" :src="itemImage(item)" fit="cover" />
            <span v-else-if="snapshotOf(item).custom_option_product" class="custom-option-placeholder">需要定制</span>
            <el-icon v-else><PictureFilled /></el-icon>
          </div>
          <div class="cart-picker-main">
            <div class="cart-picker-short-name">{{ itemShortName(item) }}</div>
            <div v-if="itemInfoRows(item).length" class="cart-picker-info-list">
              <span v-for="([label, value], index) in itemInfoRows(item)" :key="`${item.id}-${label}-${index}`">
                <b>{{ label }}</b>{{ value }}
              </span>
            </div>
          </div>
          <div class="cart-picker-qty">× {{ item.quantity }}</div>
          <div class="cart-picker-price">
            <span>{{ item.display_price_label || '单价' }} ¥{{ formatPrice(item.display_price ?? item.unit_price) }}</span>
            <strong>¥{{ formatPrice(itemDisplaySubtotal(item)) }}</strong>
          </div>
        </label>
      </el-checkbox-group>
      <el-empty v-else description="购物车暂无商品" :image-size="72">
        <el-button type="primary" @click="emit('browseMall')">去商城选品</el-button>
      </el-empty>
    </div>

    <div v-if="!hideFooter" class="cart-picker-actions">
      <el-button type="primary" :disabled="!selectedItems.length" @click="confirmSelected">
        {{ productBusiness ? '确认添加到产品清单' : `确认添加到${roomName}` }}
      </el-button>
    </div>
  </div>
</template>

<style scoped>
.cart-solution-panel {
  min-height: 100%;
  padding: 0 2px 24px;
}

.cart-picker-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
  padding: 10px 12px;
  border: 1px solid #dbeafe;
  border-radius: 8px;
  color: #475569;
  background: #f8fafc;
  font-size: 13px;
  font-weight: 700;
}

.cart-picker-summary strong {
  color: #0f172a;
  font-size: 16px;
}

.cart-picker-body {
  min-height: 260px;
  overflow: visible;
}

.cart-picker-list {
  display: grid;
  gap: 8px;
}

.cart-picker-row {
  display: grid;
  grid-template-columns: 24px 64px minmax(0, 1fr) max-content minmax(124px, 20%);
  align-items: center;
  gap: 12px;
  min-height: 108px;
  padding: 14px 16px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  cursor: pointer;
}

.cart-picker-row:hover {
  border-color: #93c5fd;
  background: #f8fbff;
}

.cart-picker-image {
  width: 64px;
  height: 64px;
  display: grid;
  place-items: center;
  overflow: hidden;
  border-radius: 7px;
  color: #94a3b8;
  background: #f1f5f9;
}

.cart-picker-image :deep(.el-image) {
  width: 100%;
  height: 100%;
}

.custom-option-placeholder {
  padding: 4px;
  color: #64748b;
  font-size: 10px;
  font-weight: 700;
  line-height: 1.2;
  text-align: center;
}

.cart-picker-main {
  min-width: 0;
  display: grid;
  align-content: center;
  gap: 7px;
}

.cart-picker-info-list {
  display: flex;
  min-width: 0;
  flex-wrap: wrap;
  gap: 5px 16px;
}

.cart-picker-info-list span,
.cart-picker-empty-info {
  overflow: hidden;
  color: #64748b;
  font-size: 12px;
  line-height: 1.35;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cart-picker-short-name {
  display: block;
  min-width: 0;
  overflow: hidden;
  color: #0f172a;
  font-size: 20px;
  font-weight: 850;
  line-height: 1.2;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cart-picker-info-list b {
  margin-right: 4px;
  color: #94a3b8;
  font-size: 11px;
  font-weight: 700;
}

.cart-picker-empty-info {
  color: #94a3b8;
}

.cart-picker-qty,
.cart-picker-price {
  text-align: right;
  font-weight: 800;
}

.cart-picker-qty {
  color: #64748b;
}

.cart-picker-price {
  display: flex;
  width: auto;
  min-width: 124px;
  align-self: center;
  flex-direction: column;
  align-items: flex-end;
  justify-content: center;
  gap: 4px;
  color: #0f172a;
  line-height: 1.2;
}

.cart-picker-price span {
  color: #94a3b8;
  font-size: 11px;
  font-weight: 600;
}

.cart-picker-price strong {
  color: #0f172a;
  font-size: 14px;
  font-weight: 850;
  font-variant-numeric: tabular-nums;
}

.cart-picker-actions {
  position: sticky;
  bottom: 0;
  display: flex;
  justify-content: flex-end;
  margin-top: 14px;
  padding: 12px 0 4px;
  border-top: 1px solid #e2e8f0;
  background: rgba(255, 255, 255, 0.96);
  backdrop-filter: blur(8px);
}

@media (max-width: 720px) {
  .cart-picker-row {
    grid-template-columns: 24px 48px minmax(0, 1fr) minmax(116px, 28%);
    min-height: 96px;
    padding: 12px;
  }

  .cart-picker-image {
    width: 48px;
    height: 48px;
  }

  .cart-picker-qty {
    display: none;
  }

  .cart-picker-price {
    width: auto;
    min-width: 116px;
  }
}
</style>
