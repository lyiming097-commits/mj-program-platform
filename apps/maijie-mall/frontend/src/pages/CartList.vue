<template>
  <div class="cart-page">
    <header class="cart-head">
      <div>
        <span class="cart-kicker">迈杰商城</span>
        <h1>购物车</h1>
        <p>勾选要保留询价的产品，形成一份清晰的产品清单。</p>
      </div>
      <div class="cart-actions">
        <el-button type="primary" :disabled="!summary.selected_count" @click="router.push('/projects')">
          <el-icon><Document /></el-icon>选择项目方案
        </el-button>
        <el-button plain @click="router.push('/mall')">
          <el-icon><Goods /></el-icon>继续选品
        </el-button>
        <el-popconfirm title="确定清空购物车吗？" @confirm="clearCart">
          <template #reference>
            <el-button plain type="danger" :disabled="!items.length">清空</el-button>
          </template>
        </el-popconfirm>
      </div>
    </header>

    <section class="summary-strip" v-if="hasLoaded">
      <div>
        <span>收藏商品</span>
        <strong>{{ summary.count }}</strong>
      </div>
      <div>
        <span>保留询价</span>
        <strong>{{ summary.selected_count }}</strong>
      </div>
      <div>
        <span>询价小计</span>
        <strong>¥{{ formatPrice(summary.selected_total) }}</strong>
      </div>
    </section>

    <main class="cart-panel" v-loading="loading">
      <el-alert v-if="cartError" :title="cartError" type="error" :closable="false" show-icon>
        <el-button size="small" @click="loadCart">重新加载购物车</el-button>
      </el-alert>
      <div class="cart-toolbar" v-if="items.length">
        <el-checkbox :model-value="allSelected" :indeterminate="isIndeterminate" @change="toggleAll">
          全选保留询价
        </el-checkbox>
      </div>

      <div class="cart-list" v-if="items.length">
        <article v-for="item in items" :key="item.id" class="cart-row" :class="{ muted: !item.selected }">
          <el-checkbox :aria-label="`选择${item.product_name || item.snapshot_json?.name || '商品'}`" class="row-check" :model-value="item.selected" @change="value => updateSelected(item, value)" />
          <button type="button" class="row-img" :aria-label="`查看${item.product_name || item.snapshot_json?.name || '商品'}`" @click="goProduct(item.product_id)">
            <el-image v-if="itemImage(item)" :src="itemImage(item)" fit="contain">
              <template #error>
                <div class="row-img-pl"><el-icon><PictureFilled /></el-icon></div>
              </template>
            </el-image>
            <div v-else class="row-img-pl" :class="{ 'is-custom-option': item.snapshot_json?.custom_option_product }">
              <span v-if="item.snapshot_json?.custom_option_product">需要定制</span>
              <el-icon v-else><PictureFilled /></el-icon>
            </div>
          </button>
          <div class="row-main">
            <button type="button" class="row-name" @click="goProduct(item.product_id)">{{ item.snapshot_json?.name || '--' }}</button>
            <div class="row-meta">
              <span v-if="item.snapshot_json?.brand">{{ item.snapshot_json.brand }}</span>
              <span v-if="item.snapshot_json?.model">{{ item.snapshot_json.model }}</span>
              <span v-if="item.snapshot_json?.category_name">{{ item.snapshot_json.category_name }}</span>
            </div>
            <div v-if="customizationPoints(item).length" class="row-custom">
              <div class="row-custom-head">
                <el-icon><EditPen /></el-icon>
                <span>{{ customizationInfo(item).summary || '定制需求' }}</span>
                <button type="button" @click="openCustomizationDetail(item)">查看详情</button>
              </div>
              <div class="row-custom-list">
                <span v-for="point in customizationPoints(item)" :key="point.key || point.label">
                  {{ point.label || `${point.key || ''}区` }}：{{ point.note || (point.image ? '已上传参考图' : '已填写') }}
                  <em v-if="point.image">参考图</em>
                </span>
              </div>
            </div>
            <div v-if="quoteCustomization(item)?.enabled" class="row-quote-custom">
              <div>
                <el-icon><EditPen /></el-icon>
                <span>定制属性</span>
                <strong>{{ quoteCustomization(item).content }}</strong>
              </div>
              <em v-if="quoteCustomization(item).attachments?.length">{{ quoteCustomization(item).attachments.length }} 个附件</em>
            </div>
          </div>
          <div class="row-price">
            <el-tag v-if="item.snapshot_json?.price_status === 'pending' || item.snapshot_json?.custom_option_product" type="warning" size="small">参考价格 · 待核价</el-tag>
            <span>{{ item.display_price_label || '单价' }}</span>
            <strong>¥{{ formatPrice(item.display_price ?? item.unit_price) }}</strong>
          </div>
          <el-input-number
            :aria-label="`${item.product_name || item.snapshot_json?.name || '商品'}数量`"
            class="row-qty"
            :model-value="item.quantity"
            :min="PRODUCT_QUANTITY_MIN"
            :max="999999"
            :step="PRODUCT_QUANTITY_STEP"
            :precision="3"
            size="small"
            @change="value => updateQty(item, value)"
          />
          <div class="row-subtotal">
            <span>小计</span>
            <strong>¥{{ formatPrice(item.display_subtotal ?? item.subtotal) }}</strong>
          </div>
          <el-popconfirm title="从购物车移除此商品？" @confirm="removeItem(item)">
            <template #reference>
              <el-button :aria-label="`移除${item.product_name || item.snapshot_json?.name || '商品'}`" class="row-remove" circle plain :icon="'Delete'" />
            </template>
          </el-popconfirm>
        </article>
      </div>

      <el-empty v-else-if="hasLoaded && !loading && !cartError" description="购物车还是空的" :image-size="80">
        <el-button type="primary" @click="router.push('/mall')">去商城选品</el-button>
      </el-empty>
    </main>

    <el-dialog
      v-model="customDetailVisible"
      title="定制详情"
      width="920px"
      class="custom-detail-dialog"
      append-to-body
    >
      <div v-if="selectedCustomItem" class="custom-detail">
        <div class="custom-detail-head">
          <div class="custom-detail-product">
            <div class="custom-detail-img">
              <el-image v-if="itemImage(selectedCustomItem)" :src="itemImage(selectedCustomItem)" fit="contain">
                <template #error>
                  <div class="custom-detail-img-pl"><el-icon><PictureFilled /></el-icon></div>
                </template>
              </el-image>
              <div v-else class="custom-detail-img-pl"><el-icon><PictureFilled /></el-icon></div>
            </div>
            <div>
              <strong>{{ selectedCustomItem.snapshot_json?.name || '--' }}</strong>
              <span>{{ [selectedCustomItem.snapshot_json?.brand, selectedCustomItem.snapshot_json?.model].filter(Boolean).join(' / ') || '暂无品牌型号' }}</span>
              <em>{{ customizationInfo(selectedCustomItem).summary || '定制需求' }}</em>
            </div>
          </div>
          <div class="custom-detail-price">
            <span>收藏数量</span>
            <strong>{{ formatProductQuantity(selectedCustomItem.quantity) }}</strong>
          </div>
        </div>

        <div class="custom-detail-body">
          <div class="custom-map-gallery">
            <div
              v-for="image in customizationMapImages(selectedCustomItem)"
              :key="image.id"
              class="custom-map-preview"
            >
              <img :src="image.url" alt="定制位置示意图" />
              <span>{{ image.title }}</span>
              <button
                v-for="point in customizationPointsByImage(selectedCustomItem, image.id)"
                :key="point.key || point.label"
                type="button"
                class="custom-map-pin"
                :style="{ left: point.left || '50%', top: point.top || '50%' }"
              >
                {{ point.key || point.label }}
              </button>
            </div>
          </div>
          <div class="custom-point-detail-list">
            <article v-for="point in customizationPoints(selectedCustomItem)" :key="point.key || point.label" class="custom-point-detail">
              <div class="custom-point-detail-title">
                <span>{{ point.label || `${point.key || ''}区` }}</span>
                <strong>{{ point.position || point.title || '定制位置' }}</strong>
              </div>
              <div v-if="customPointFields(point).length" class="custom-point-specs">
                <span v-for="field in customPointFields(point)" :key="field.label">{{ field.label }}：{{ field.value }}</span>
              </div>
              <p>{{ point.note || '未填写文字说明' }}</p>
              <div v-if="point.image" class="custom-point-image">
                <img :src="point.image" alt="定制参考图" />
              </div>
            </article>
          </div>
        </div>
      </div>
      <template #footer>
        <el-button type="primary" @click="customDetailVisible = false">关闭</el-button>
      </template>
    </el-dialog>

    <RouteDrawer
      v-if="productDetailVisible"
      title="商品详情"
      size="72%"
      :level="2"
      :closing="productDetailClosing"
      @close="closeProductDetail"
      @closed="finishCloseProductDetail"
    >
      <ProductDetail
        v-if="selectedProductId"
        ref="productDetailRef"
        :product-id="selectedProductId"
        embedded
        @close="closeProductDetail"
      />
    </RouteDrawer>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, shallowRef } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import api from '../api'
import RouteDrawer from '../components/RouteDrawer.vue'
import ProductDetail from './ProductDetail.vue'
import {
  formatProductQuantity,
  normalizeProductQuantity,
  PRODUCT_QUANTITY_MIN,
  PRODUCT_QUANTITY_STEP,
} from '../utils/productQuantity'

const router = useRouter()
const loading = ref(false)
const hasLoaded = ref(false)
const cartError = ref('')
let cartRequestId = 0
let cartMutationQueue = Promise.resolve()
const items = ref([])
const customDetailVisible = ref(false)
const selectedCustomItem = ref(null)
const productDetailVisible = shallowRef(false)
const productDetailRef = ref(null)
const productDetailClosing = shallowRef(false)
const selectedProductId = shallowRef(null)
const summary = reactive({ total: 0, selected_total: 0, count: 0, selected_count: 0 })
let pricePreferenceExpiryTimer = null

const allSelected = computed(() => items.value.length > 0 && items.value.every(item => item.selected))
const isIndeterminate = computed(() => items.value.some(item => item.selected) && !allSelected.value)

function applySummary(data = {}) {
  items.value = data.items || []
  summary.total = data.total_amount ?? data.total ?? 0
  summary.selected_total = data.selected_amount ?? data.selected_total ?? 0
  summary.count = data.total_count ?? data.count ?? 0
  summary.selected_count = data.selected_count ?? 0
}

async function loadCart() {
  const requestId = ++cartRequestId
  loading.value = true
  try {
    const res = await api.get('/cart-items')
    if (requestId !== cartRequestId) return
    applySummary(res.data || {})
    hasLoaded.value = true
    cartError.value = ''
  } catch {
    if (requestId === cartRequestId) cartError.value = '购物车加载失败，已有商品已保留，请重试'
  } finally {
    if (requestId === cartRequestId) loading.value = false
  }
}

async function loadPricePreferenceSummary() {
  const response = await api.get('/mall-price-preference', { params: { summary: 1 } })
  schedulePricePreferenceExpiry(response.data)
}

function schedulePricePreferenceExpiry(preference = {}) {
  if (pricePreferenceExpiryTimer) window.clearTimeout(pricePreferenceExpiryTimer)
  pricePreferenceExpiryTimer = null
  const expiresAt = Date.parse(preference.display_expires_at || '')
  if (!Number.isFinite(expiresAt)) return
  pricePreferenceExpiryTimer = window.setTimeout(async () => {
    pricePreferenceExpiryTimer = null
    await Promise.allSettled([loadPricePreferenceSummary(), loadCart()])
    ElMessage.info('价格显示时间已结束，已恢复为媒体价格')
  }, Math.max(expiresAt - Date.now() + 250, 0))
}

// One queue preserves ordering across row edits, select-all and deletion.
// Refresh only after the last queued write, so an earlier GET cannot roll the UI back.
let queuedCartMutations = 0
function mutateCart(method, path, payload, message) {
  queuedCartMutations += 1
  cartRequestId += 1
  const task = cartMutationQueue.then(async () => {
    try {
      await api[method](path, payload)
      cartError.value = ''
      if (message) ElMessage.success(message)
    } catch {
      cartError.value = '购物车修改未保存，请重新加载后重试'
    } finally {
      queuedCartMutations -= 1
      if (!queuedCartMutations) {
        const mutationError = cartError.value
        await loadCart()
        if (mutationError) cartError.value = mutationError
      }
    }
  })
  cartMutationQueue = task.catch(() => {})
  return task
}

function updateQty(item, value) {
  const quantity = normalizeProductQuantity(value, item.quantity)
  item.quantity = quantity
  return mutateCart('put', `/cart-items/${item.id}`, { quantity })
}
function updateSelected(item, value) {
  item.selected = Boolean(value)
  return mutateCart('put', `/cart-items/${item.id}`, { selected: item.selected })
}
function toggleAll(value) {
  items.value.forEach(item => { item.selected = Boolean(value) })
  return mutateCart('put', '/cart-items/selection/batch', { selected: Boolean(value) })
}
function removeItem(item) { return mutateCart('delete', `/cart-items/${item.id}`, undefined, '已移出购物车') }
function clearCart() { return mutateCart('delete', '/cart-items', undefined, '购物车已清空') }

function itemImage(item) {
  const snap = item?.snapshot_json || {}
  const value = snap.image_url || snap.image_preview_url || snap.image_urls || snap.images || item?.image_url
  const first = Array.isArray(value)
    ? value.find(row => typeof row === 'string' ? row : row?.url || row?.preview_url)
    : value
  const url = typeof first === 'string' ? first : first?.preview_url || first?.url || ''
  if (String(url).startsWith('/media/')) return `/maijie-mall-media/${String(url).slice('/media/'.length)}`
  return url || null
}

function customizationInfo(item) {
  return item?.snapshot_json?.customization || {}
}

function quoteCustomization(item) {
  return item?.snapshot_json?.quote_customization || null
}

function customizationPoints(item) {
  return Array.isArray(customizationInfo(item).points) ? customizationInfo(item).points : []
}

function customizationMapImages(item) {
  const info = customizationInfo(item)
  const rawImages = Array.isArray(info.map_images) && info.map_images.length
    ? info.map_images
    : [{ id: 'map_1', url: info.map_image || '/customization/custom-map.jpg', title: '定制图 1' }]
  return rawImages
    .map((image, index) => ({
      id: String(image.id || `map_${index + 1}`).trim(),
      url: String(image.url || info.map_image || '/customization/custom-map.jpg').trim(),
      title: String(image.title || `定制图 ${index + 1}`).trim(),
    }))
    .filter(image => image.id && image.url)
}

function customizationPointsByImage(item, imageId) {
  const images = customizationMapImages(item)
  const defaultImageId = images[0]?.id || 'map_1'
  return customizationPoints(item).filter(point => (point.image_id || defaultImageId) === imageId)
}

function customPointFields(point) {
  const fixedFields = [
    { label: '标准尺寸', value: point?.size },
    { label: '推荐工艺', value: point?.craft },
    { label: '图纸编号', value: point?.code },
  ]
  const fields = Array.isArray(point?.fields) && point.fields.length
    ? point.fields
    : [...fixedFields, ...(Array.isArray(point?.extra_fields) ? point.extra_fields : [])]
  return fields
    .map(field => ({
      label: String(field.label || field.name || '').trim(),
      value: String(field.value ?? field.content ?? '').trim(),
    }))
    .filter(field => field.label && field.value)
}

function openCustomizationDetail(item) {
  selectedCustomItem.value = item
  customDetailVisible.value = true
}

function goProduct(id) {
  selectedProductId.value = id
  productDetailClosing.value = false
  productDetailVisible.value = true
}

function closeProductDetail() {
  if (productDetailRef.value?.cardCoverSaving) return
  productDetailClosing.value = true
}

function finishCloseProductDetail() {
  productDetailVisible.value = false
  productDetailClosing.value = false
  selectedProductId.value = null
}

function formatPrice(v) {
  if (v == null) return '0.00'
  return Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 2 })
}

onMounted(() => Promise.allSettled([loadCart(), loadPricePreferenceSummary()]))
onBeforeUnmount(() => {
  if (pricePreferenceExpiryTimer) window.clearTimeout(pricePreferenceExpiryTimer)
})
</script>

<style scoped>
button.row-name { appearance: none; padding: 0; border: 0; background: transparent; text-align: left; font-family: inherit; cursor: pointer; }
button.row-img { appearance: none; padding: 0; cursor: pointer; }
button.row-name:focus-visible, button.row-img:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: 2px; }
.cart-page {
  box-sizing: border-box;
  width: 100%;
  max-width: 1220px;
  margin: 0 auto;
  color: #111827;
}

.cart-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 18px;
  margin-bottom: 16px;
}

.cart-kicker {
  color: #2563eb;
  font-size: 12px;
  font-weight: 900;
  letter-spacing: 1px;
}

.cart-head h1 {
  margin: 5px 0 6px;
  font-size: 28px;
  line-height: 1.15;
  font-weight: 900;
}

.cart-head p {
  margin: 0;
  color: #64748b;
  font-size: 13px;
}

.cart-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.summary-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}

.summary-strip div {
  padding: 16px;
  border: 1px solid #475569;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 10px 26px rgba(15, 23, 42, 0.05);
}

.summary-strip span {
  display: block;
  color: #64748b;
  font-size: 12px;
  font-weight: 800;
}

.summary-strip strong {
  display: block;
  margin-top: 6px;
  color: #1d4ed8;
  font-size: 24px;
  font-weight: 900;
}

.cart-panel {
  min-height: 420px;
  padding: 16px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 14px 34px rgba(15, 23, 42, 0.05);
}

.cart-toolbar {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  gap: 12px;
  padding: 0 4px 12px;
  border-bottom: 1px solid #e2e8f0;
  color: #64748b;
  font-size: 13px;
}

.cart-list {
  display: flex;
  flex-direction: column;
}

.cart-row {
  display: grid;
  grid-template-columns: 28px 76px minmax(0, 1fr) 112px 116px 128px 42px;
  align-items: center;
  gap: 14px;
  padding: 16px 4px;
  border-bottom: 1px solid #eef2f7;
}

.cart-row:last-child {
  border-bottom: none;
}

.cart-row.muted {
  opacity: 0.58;
}

.row-check {
  justify-self: center;
}

.row-img,
.row-img :deep(.el-image),
.row-img-pl {
  width: 76px;
  height: 76px;
  border-radius: 8px;
}

.row-img {
  overflow: hidden;
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  cursor: pointer;
}

.row-img-pl {
  display: flex;
  align-items: center;
  justify-content: center;
  color: #94a3b8;
}

.row-img-pl.is-custom-option {
  padding: 6px;
  box-sizing: border-box;
  color: #64748b;
  font-size: 11px;
  font-weight: 700;
  line-height: 1.2;
  text-align: center;
}

.row-main {
  min-width: 0;
}

.row-name {
  color: #111827;
  font-size: 15px;
  font-weight: 900;
  line-height: 1.35;
  cursor: pointer;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.row-name:hover {
  color: #2563eb;
}

.row-meta {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 8px;
}

.row-meta span,
.row-sku {
  max-width: 220px;
  padding: 3px 8px;
  border-radius: 999px;
  background: #f8fafc;
  color: #1d4ed8;
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.row-sku {
  display: inline-block;
  margin-top: 8px;
  background: #f1f5f9;
  color: #475569;
}

.row-custom {
  width: min(100%, 560px);
  margin-top: 10px;
  padding: 10px 12px;
  border: 1px solid #475569;
  border-radius: 8px;
  background: #f8fafc;
}

.row-custom-head {
  display: flex;
  align-items: center;
  gap: 6px;
  color: #2563eb;
  font-size: 13px;
  font-weight: 900;
}

.row-custom-head button {
  margin-left: auto;
  padding: 0;
  border: 0;
  background: transparent;
  color: #1d4ed8;
  font-size: 12px;
  font-weight: 900;
  cursor: pointer;
}

.row-custom-head button:hover {
  color: #2563eb;
}

.row-custom-list {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  margin-top: 8px;
}

.row-custom-list span {
  max-width: 100%;
  padding: 4px 8px;
  border-radius: 7px;
  background: #fff;
  color: #475569;
  font-size: 12px;
  line-height: 1.45;
  word-break: break-word;
}

.row-custom-list em {
  margin-left: 6px;
  color: #1d4ed8;
  font-style: normal;
  font-weight: 900;
}

.row-quote-custom {
  display: flex;
  width: min(100%, 560px);
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: 8px;
  padding: 9px 11px;
  border: 1px solid #bfdbfe;
  border-radius: 8px;
  background: #eff6ff;
}
.row-quote-custom > div { display: flex; min-width: 0; align-items: center; gap: 6px; }
.row-quote-custom span { flex: 0 0 auto; color: #1d4ed8; font-size: 12px; font-weight: 800; }
.row-quote-custom strong { overflow: hidden; color: #475569; font-size: 12px; font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
.row-quote-custom em { flex: 0 0 auto; color: #2563eb; font-size: 11px; font-style: normal; }

.row-price span,
.row-subtotal span {
  display: block;
  color: #94a3b8;
  font-size: 12px;
  font-weight: 800;
}

.row-price strong,
.row-subtotal strong {
  display: block;
  margin-top: 4px;
  color: #111827;
  font-size: 15px;
  font-weight: 900;
}

.row-subtotal strong {
  color: #e11d48;
}

.row-qty {
  width: 116px;
}

.row-remove {
  justify-self: end;
}

.custom-detail-dialog :deep(.el-dialog) {
  max-width: calc(100vw - 32px);
  border-radius: 8px;
  overflow: hidden;
}

.custom-detail-dialog :deep(.el-dialog__header) {
  margin: 0;
  padding: 18px 22px;
  border-bottom: 1px solid #e2e8f0;
}

.custom-detail-dialog :deep(.el-dialog__title) {
  color: #111827;
  font-size: 18px;
  font-weight: 900;
}

.custom-detail-dialog :deep(.el-dialog__body) {
  padding: 18px 22px;
  background: #f8fafc;
}

.custom-detail-dialog :deep(.el-dialog__footer) {
  padding: 14px 22px 18px;
  border-top: 1px solid #e2e8f0;
}

.custom-detail {
  display: grid;
  gap: 14px;
}

.custom-detail-head {
  display: flex;
  align-items: stretch;
  justify-content: space-between;
  gap: 12px;
}

.custom-detail-product,
.custom-detail-price {
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
}

.custom-detail-product {
  flex: 1;
  min-width: 0;
  display: grid;
  grid-template-columns: 74px minmax(0, 1fr);
  gap: 12px;
  padding: 12px;
}

.custom-detail-img,
.custom-detail-img :deep(.el-image),
.custom-detail-img-pl {
  width: 74px;
  height: 74px;
  border-radius: 8px;
}

.custom-detail-img {
  overflow: hidden;
  border: 1px solid #e2e8f0;
  background: #f8fafc;
}

.custom-detail-img-pl {
  display: flex;
  align-items: center;
  justify-content: center;
  color: #94a3b8;
}

.custom-detail-product strong,
.custom-detail-product span,
.custom-detail-product em {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
}

.custom-detail-product strong {
  color: #111827;
  font-size: 16px;
  font-weight: 900;
  line-height: 1.35;
}

.custom-detail-product span {
  margin-top: 6px;
  color: #64748b;
  font-size: 12px;
  white-space: nowrap;
}

.custom-detail-product em {
  margin-top: 8px;
  color: #2563eb;
  font-size: 13px;
  font-style: normal;
  font-weight: 900;
}

.custom-detail-price {
  width: 120px;
  padding: 12px;
}

.custom-detail-price span {
  display: block;
  color: #64748b;
  font-size: 12px;
  font-weight: 800;
}

.custom-detail-price strong {
  display: block;
  margin-top: 8px;
  color: #111827;
  font-size: 24px;
  font-weight: 900;
}

.custom-detail-body {
  display: grid;
  grid-template-columns: minmax(300px, 0.95fr) minmax(0, 1.05fr);
  gap: 14px;
}

.custom-map-gallery {
  display: grid;
  gap: 10px;
  max-height: 520px;
  overflow: auto;
  padding-right: 2px;
}

.custom-map-preview,
.custom-point-detail {
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
}

.custom-map-preview {
  position: relative;
  overflow: hidden;
}

.custom-map-preview img {
  display: block;
  width: 100%;
  aspect-ratio: 16 / 10;
  object-fit: cover;
}

.custom-map-preview > span {
  position: absolute;
  left: 10px;
  top: 10px;
  z-index: 2;
  padding: 4px 8px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.72);
  color: #fff;
  font-size: 12px;
  font-weight: 900;
}

.custom-map-pin {
  position: absolute;
  z-index: 2;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  transform: translate(-50%, -50%);
  border: 2px solid #fff;
  border-radius: 999px;
  background: #2563eb;
  color: #fff;
  font-size: 12px;
  font-weight: 900;
  pointer-events: none;
  box-shadow: 0 8px 18px rgba(15, 23, 42, 0.24);
}

.custom-point-detail-list {
  display: grid;
  gap: 10px;
  max-height: 520px;
  overflow: auto;
  padding-right: 2px;
}

.custom-point-detail {
  padding: 12px;
}

.custom-point-detail-title {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.custom-point-detail-title span {
  flex-shrink: 0;
  padding: 4px 8px;
  border-radius: 999px;
  background: #2563eb;
  color: #fff;
  font-size: 12px;
  font-weight: 900;
}

.custom-point-detail-title strong {
  color: #111827;
  font-size: 14px;
  font-weight: 900;
  line-height: 1.4;
  text-align: right;
}

.custom-point-specs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 10px;
}

.custom-point-specs span {
  padding: 3px 7px;
  border-radius: 7px;
  background: #f8fafc;
  color: #1d4ed8;
  font-size: 12px;
  font-weight: 800;
}

.custom-point-detail p {
  margin: 10px 0 0;
  color: #475569;
  font-size: 13px;
  line-height: 1.75;
  white-space: pre-wrap;
  word-break: break-word;
}

.custom-point-image {
  margin-top: 10px;
}

.custom-point-image img {
  display: block;
  max-width: 100%;
  max-height: 220px;
  object-fit: contain;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
}

@media (max-width: 900px) {
  .cart-head {
    align-items: flex-start;
    flex-direction: column;
  }

  .summary-strip {
    grid-template-columns: 1fr;
  }

  .cart-row {
    grid-template-columns: 28px 68px minmax(0, 1fr);
  }

  .row-price,
  .row-qty,
  .row-subtotal,
  .row-remove {
    grid-column: 3;
  }

  .row-remove {
    justify-self: start;
  }

  .custom-detail-head,
  .custom-detail-body {
    grid-template-columns: 1fr;
    flex-direction: column;
  }

  .custom-detail-price {
    width: auto;
  }
}

/* Candidate-management visual language: one quiet workspace with staged summary blocks. */
.cart-page {
  max-width: none;
  min-height: calc(100vh - 84px);
  overflow: hidden;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.05);
}

.cart-head {
  min-height: 58px;
  box-sizing: border-box;
  align-items: center;
  gap: 12px;
  margin: 0;
  padding: 8px 16px;
  border-bottom: 1px solid #e2e8f0;
}

.cart-kicker {
  display: block;
  margin-bottom: 1px;
  color: #64748b;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0;
}

.cart-head h1 {
  margin: 0;
  color: #0f172a;
  font-size: 16px;
  font-weight: 750;
  line-height: 1.25;
}

.cart-head p {
  margin-top: 2px;
  font-size: 12px;
  line-height: 1.3;
}

.cart-actions {
  gap: 8px;
}

.cart-actions :deep(.el-button) {
  height: 34px;
  margin: 0;
  border-radius: 6px;
  font-size: 12px;
  font-weight: 700;
}

.summary-strip {
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin: 0;
  padding: 12px 16px;
}

.summary-strip div {
  --summary-bg: #f5f8ff;
  --summary-border: #dbe7fb;
  --summary-accent: #2563eb;
  --summary-text: #1d4ed8;
  position: relative;
  min-height: 64px;
  box-sizing: border-box;
  padding: 11px 14px 11px 30px;
  border-color: var(--summary-border);
  border-radius: 16px;
  background: var(--summary-bg);
  box-shadow: 0 6px 18px rgba(30, 58, 95, 0.07);
}

.summary-strip div::before {
  position: absolute;
  left: 14px;
  top: 17px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--summary-accent);
  content: '';
}

.summary-strip div:nth-child(2) {
  --summary-bg: #ecfeff;
  --summary-border: #bdeef0;
  --summary-accent: #0891b2;
  --summary-text: #0e7490;
}

.summary-strip div:nth-child(3) {
  --summary-bg: #f4f9ec;
  --summary-border: #dce9c7;
  --summary-accent: #65a30d;
  --summary-text: #4d7c0f;
}

.summary-strip span {
  color: var(--summary-text);
  font-size: 12px;
  font-weight: 700;
}

.summary-strip strong {
  margin-top: 3px;
  color: var(--summary-text);
  font-size: 18px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
}

.cart-panel {
  min-height: 420px;
  margin: 0;
  padding: 0 16px 16px;
  border: 0;
  border-radius: 0;
  box-shadow: none;
}

.cart-toolbar {
  min-height: 44px;
  box-sizing: border-box;
  padding: 6px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  background: #f8fafc;
}

.cart-list {
  gap: 12px;
  padding-top: 12px;
}

.cart-row {
  padding: 14px;
  border: 1px solid #e2e8f0;
  border-radius: 16px;
  background: #fff;
  box-shadow: 0 3px 10px rgba(15, 23, 42, 0.06);
  transition: border-color 0.2s ease, box-shadow 0.2s ease, transform 0.2s ease, opacity 0.2s ease;
}

.cart-row:last-child {
  border-bottom: 1px solid #e2e8f0;
}

.cart-row:hover {
  border-color: #cbd5e1;
  box-shadow: 0 8px 16px rgba(15, 23, 42, 0.1);
  transform: translateY(-2px);
}

.cart-row.muted {
  opacity: 0.64;
  background: #fbfcfe;
}

.row-img,
.row-img :deep(.el-image),
.row-img-pl {
  border-radius: 12px;
}

.row-name {
  font-size: 14px;
  font-weight: 800;
}

.row-meta span,
.row-sku {
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: #f8fafc;
  color: #475569;
}

.row-custom {
  border-color: #dbeafe;
  border-radius: 12px;
  background: #f8fbff;
}

.row-remove {
  border-color: #e2e8f0;
}

@media (max-width: 900px) {
  .cart-page {
    min-height: calc(100dvh - 72px);
    overflow: visible;
  }

  .cart-head {
    min-height: auto;
    align-items: stretch;
    padding: 10px 12px;
  }

  .cart-head p {
    display: none;
  }

  .cart-actions {
    justify-content: flex-start;
  }

  .summary-strip {
    display: flex;
    gap: 10px;
    overflow-x: auto;
    padding: 10px 12px 14px;
    scroll-padding-inline: 12px;
    scroll-snap-type: x mandatory;
    scrollbar-width: none;
  }

  .summary-strip::-webkit-scrollbar {
    display: none;
  }

  .summary-strip div {
    width: min(72vw, 280px);
    min-width: min(72vw, 280px);
    scroll-snap-align: start;
  }

  .cart-panel {
    padding: 0 12px 14px;
  }

  .cart-row {
    grid-template-columns: 26px 68px minmax(0, 1fr);
    gap: 10px;
    padding: 12px;
  }

  .row-img,
  .row-img :deep(.el-image),
  .row-img-pl {
    width: 68px;
    height: 68px;
  }

  .row-price,
  .row-qty,
  .row-subtotal,
  .row-remove {
    grid-column: 3;
  }

  .row-price,
  .row-subtotal {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }

  .row-price strong,
  .row-subtotal strong {
    margin: 0;
  }

  .row-remove {
    justify-self: start;
  }
}
@media (max-width: 900px) {
  .summary-strip { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); overflow: visible; }
  .summary-strip div { width: auto; min-width: 0; }
  .summary-strip div:nth-child(3) { grid-column: 1 / -1; grid-row: 1; }
}
</style>
