<template>
  <div ref="tempDetailRef" class="temp-detail" :class="{ 'pick-mode': pickMode, embedded: props.embedded }" v-loading="loading">
    <Teleport v-if="quickNavTarget" :to="quickNavTarget">
      <nav v-if="product" class="temp-product-quick-nav" aria-label="临时商品详情快捷入口">
        <button
          v-for="item in quickNavItems"
          :key="item.key"
          type="button"
          :title="item.label"
          @click="scrollToDetailSection(item.key)"
        >
          <component :is="item.icon" :size="15" />
          <span>{{ item.label }}</span>
        </button>
      </nav>
    </Teleport>
    <div v-if="pickMode" class="top-bar">
      <div v-if="product && pickMode" class="top-actions">
        <el-button plain @click="goTempList">
          <el-icon><Box /></el-icon>
          返回临时库
        </el-button>
        <el-button v-if="!isHistoryPick && !product.converted" type="primary" :loading="picking" @click="pickProduct">
          加入当前教室
        </el-button>
        <el-button plain @click="backToSolution">
          返回方案
        </el-button>
      </div>
    </div>

    <div v-if="pickMode" class="pick-context-strip">
      <div class="context-path">
        <span v-for="(item, index) in contextPathItems" :key="item.label" class="context-chip">
          <small>{{ item.label }}</small>
          <strong>{{ item.value }}</strong>
          <el-icon v-if="index < contextPathItems.length - 1"><ArrowRight /></el-icon>
        </span>
      </div>
      <div class="context-actions">
        <el-button plain @click="goTempList">继续选临时产品</el-button>
        <el-button type="primary" @click="backToSolution">返回方案</el-button>
      </div>
    </div>

    <template v-if="product">
      <section v-if="!pickMode && isPendingReview" class="review-panel">
        <div class="review-copy">
          <div class="review-title">
            <el-icon><Tickets /></el-icon>
            待审核入库
          </div>
          <p>
            {{ product.conversion_requested_by_name || product.created_by_name || '业务员' }}
            于 {{ fmtTime(product.conversion_requested_at) }} 提交转正式商品申请。
          </p>
          <p v-if="product.conversion_note">申请说明：{{ product.conversion_note }}</p>
        </div>
      </section>

      <div class="detail-main">
        <section class="gallery-panel">
          <div class="gallery-main">
            <el-image
              v-if="mainImage"
              :src="mainImage"
              fit="contain"
              :preview-src-list="allImages"
              :initial-index="currentImg"
              class="gallery-img"
            >
              <template #error>
                <div class="gallery-pl"><el-icon :size="56"><PictureFilled /></el-icon></div>
              </template>
            </el-image>
            <div v-else class="gallery-pl"><el-icon :size="56"><PictureFilled /></el-icon></div>
            <button
              v-if="allImages.length > 1"
              type="button"
              class="gallery-main-arrow is-left"
              aria-label="上一张图片"
              title="上一张图片"
              @click.stop="selectCurrentImage(currentImg - 1)"
            >
              <ChevronLeft :size="22" />
            </button>
            <button
              v-if="allImages.length > 1"
              type="button"
              class="gallery-main-arrow is-right"
              aria-label="下一张图片"
              title="下一张图片"
              @click.stop="selectCurrentImage(currentImg + 1)"
            >
              <ChevronRight :size="22" />
            </button>
          </div>
          <div class="gallery-thumbs" v-if="allImages.length > 1">
            <button
              v-for="(url, idx) in allImages"
              :key="idx"
              class="gallery-thumb"
              :class="{ on: currentImg === idx }"
              @click="currentImg = idx"
            >
              <el-image :src="url" fit="cover" />
            </button>
          </div>
        </section>

        <section class="info-panel">
          <div class="info-head">
            <div class="status-line">
              <span class="status-badge" :class="{ converted: product.converted, pending: product.conversion_status === 'pending' && !product.converted, rejected: product.conversion_status === 'rejected' && !product.converted }">
                {{ statusText }}
              </span>
              <span v-if="product.created_by_name">由 {{ product.created_by_name }} 录入</span>
            </div>
            <h1>{{ product.name }}</h1>
            <p v-if="product.full_name" class="product-full-name">{{ product.full_name }}</p>
            <div class="info-tags">
              <span v-if="product.brand">{{ product.brand }}</span>
              <span v-if="product.model">{{ product.model }}</span>
              <span>{{ desktopCategories ? categoryDisplayName(product.category, product.category_path) : product.category || '未分类' }}</span>
              <span>{{ product.unit || '台' }}</span>
            </div>
          </div>

          <div class="price-box">
            <div>
              <span>指导价</span>
              <strong v-if="product.guide_price">¥{{ formatPrice(product.guide_price) }}</strong>
              <strong v-else class="muted">未设置</strong>
            </div>
            <div v-if="product.cost_price != null">
              <span>成本价</span>
              <strong class="cost">¥{{ formatPrice(product.cost_price) }}</strong>
            </div>
          </div>

        </section>
      </div>

      <div class="detail-sections">
        <section ref="basicsSectionRef" class="detail-section" aria-labelledby="temp-detail-basics-title">
          <header class="detail-section-head">
            <div class="detail-section-title">
              <span aria-hidden="true"></span>
              <Database :size="17" aria-hidden="true" />
              <h2 id="temp-detail-basics-title">基础资料</h2>
            </div>
          </header>
          <div class="detail-section-body">
          <div class="internal-grid archive-grid">
            <div class="internal-item"><span>一级分类</span><strong>{{ product.category_path?.[0] || '--' }}</strong></div>
            <div class="internal-item"><span>二级分类</span><strong>{{ product.category_path?.[1] || '--' }}</strong></div>
            <div class="internal-item"><span>三级分类</span><strong>{{ product.category_path?.[2] || (!product.category_path?.length ? product.category : '') || '--' }}</strong></div>
            <div v-if="desktopCategories && isNamedCategory(product.category_path?.[3])" class="internal-item"><span>子分类</span><strong>{{ product.category_path[3] }}</strong></div>
            <div class="internal-item desktop-product-type"><span>产品类型（临时）</span><strong>{{ product.product_type || '未填写' }}</strong></div>
            <div class="internal-item"><span>产品简称</span><strong>{{ product.name || '--' }}</strong></div>
            <div class="internal-item"><span>产品名称</span><strong>{{ product.full_name || '--' }}</strong></div>
            <div class="internal-item"><span>规格型号</span><strong>{{ product.model || '--' }}</strong></div>
            <div class="internal-item"><span>金蝶代码</span><strong>{{ product.kingdee_code || '--' }}</strong></div>
            <div class="internal-item"><span>单位</span><strong>{{ product.unit || '--' }}</strong></div>
            <div class="internal-item"><span>品牌</span><strong>{{ product.brand || '--' }}</strong></div>
            <div class="internal-item"><span>生命周期</span><strong>{{ product.lifecycle || '--' }}</strong></div>
            <div class="internal-item"><span>产品毛重</span><strong>{{ formatTempProductGrossWeight(product.gross_weight) }}</strong></div>
            <div class="internal-item wide"><span>包装方式</span><strong>{{ product.packaging_method || '--' }}</strong></div>
            <div class="internal-item wide"><span>配置信息</span><strong>{{ product.configuration_info || '--' }}</strong></div>
            <div class="internal-item wide"><span>包装尺寸</span><strong>{{ formatTempProductPackageSize(product.package_size) }}</strong></div>
            <div class="internal-item wide"><span>选配件</span><strong>{{ optionalProductSummary }}</strong></div>
          </div>
          </div>
        </section>

        <section ref="parametersSectionRef" class="detail-section" aria-labelledby="temp-detail-parameters-title">
          <header class="detail-section-head">
            <div class="detail-section-title">
              <span aria-hidden="true"></span>
              <ListTree :size="17" aria-hidden="true" />
              <h2 id="temp-detail-parameters-title">产品参数</h2>
            </div>
          </header>
          <div class="detail-section-body">
          <div v-if="archiveParameterRows.length" class="archive-parameter-table">
            <div class="archive-parameter-columns">
              <strong>方案参数</strong>
              <strong>招标参数</strong>
              <strong>投标参数</strong>
            </div>
            <article v-for="row in archiveParameterRows" :key="row.id" class="archive-parameter-row">
              <div>
                <ol v-if="splitParameterItems(row.scheme).length" class="parameter-list is-scheme">
                  <li v-for="(item, index) in splitParameterItems(row.scheme)" :key="`scheme-${row.id}-${index}`">
                    <template v-if="parameterParts(item)"><strong>{{ parameterParts(item).label }}</strong>{{ parameterParts(item).value }}</template>
                    <template v-else>{{ item }}</template>
                  </li>
                </ol>
              </div>
              <div>
                <ol v-if="splitParameterItems(row.tender).length" class="parameter-list is-tender">
                  <li v-for="(item, index) in splitParameterItems(row.tender)" :key="`tender-${row.id}-${index}`">
                    <template v-if="parameterParts(item)"><strong>{{ parameterParts(item).label }}</strong>{{ parameterParts(item).value }}</template>
                    <template v-else>{{ item }}</template>
                  </li>
                </ol>
              </div>
              <div>
                <ol v-if="splitParameterItems(row.bid).length" class="parameter-list is-bid">
                  <li v-for="(item, index) in splitParameterItems(row.bid)" :key="`bid-${row.id}-${index}`">
                    <template v-if="parameterParts(item)"><strong>{{ parameterParts(item).label }}</strong>{{ parameterParts(item).value }}</template>
                    <template v-else>{{ item }}</template>
                  </li>
                </ol>
              </div>
            </article>
          </div>
          <el-empty v-else description="暂无产品参数" :image-size="50" />
          </div>
        </section>

      </div>
    </template>

    <el-empty v-else-if="!loading" description="未找到临时商品" :image-size="80" />
  </div>
</template>

<script setup>
import { categoryDisplayName, isNamedCategory, useDesktopCategoryControls } from '../utils/categoryDesktop'
import { ref, computed, nextTick, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ChevronLeft, ChevronRight, Database, ListTree } from 'lucide-vue-next'
import api from '../api'
import { splitParameterItems } from '../utils/parameterText'
import {
  formatTempProductGrossWeight,
  formatTempProductPackageSize,
  normalizeOptionalProductArchiveIds,
  normalizeTempProductGrossWeight,
  normalizeTempProductPackageSize,
  optionalProductDisplayRows,
} from '../utils/tempProductArchiveFields'

const desktopCategories = useDesktopCategoryControls()

const route = useRoute()
const router = useRouter()
const props = defineProps({
  productId: { type: [Number, String], default: null },
  embedded: { type: Boolean, default: false },
})
const effectiveProductId = computed(() => props.productId || route.params.id)
const loading = ref(false)
const product = ref(null)
const tempDetailRef = ref(null)
const basicsSectionRef = ref(null)
const parametersSectionRef = ref(null)
const quickNavTarget = ref(null)
const quickNavItems = [
  { key: 'basics', label: '基础资料', icon: Database },
  { key: 'parameters', label: '产品参数', icon: ListTree },
]
const currentImg = ref(0)
const picking = ref(false)
const solutionInfo = ref(null)
const pickMode = computed(() => route.query.pick === '1' && route.query.solution_id)
const projectScope = computed(() => String(route.query.project_scope || 'presales'))
const isHistoryPick = computed(() => pickMode.value && route.query.project_scope === 'history')
const solutionId = computed(() => Number(route.query.solution_id) || null)
const opportunityId = computed(() => Number(route.query.opportunity_id || solutionInfo.value?.opportunity_id) || null)
const targetRoom = computed(() => String(route.query.room || '未分组'))
const targetRoomLabel = computed(() => targetRoom.value || '未分组')
const contextPathItems = computed(() => [
  { label: '客户', value: solutionInfo.value?.customer_name || '--' },
  { label: '商机', value: solutionInfo.value?.opportunity_name || '--' },
  { label: '方案', value: solutionInfo.value?.name || '--' },
  { label: '教室', value: targetRoomLabel.value },
])
const isPendingReview = computed(() => product.value?.conversion_status === 'pending' && !product.value?.converted)

const allImages = computed(() => {
  if (Array.isArray(product.value?.image_urls)) return product.value.image_urls.filter(Boolean)
  if (!product.value?.image_url) return []
  const value = product.value.image_url
  if (value.startsWith('[')) {
    try {
      return JSON.parse(value)
    } catch {
      return [value]
    }
  }
  return [value]
})

const mainImage = computed(() => allImages.value[currentImg.value] || allImages.value[0] || null)

function selectCurrentImage(index) {
  if (!allImages.value.length) return
  const count = allImages.value.length
  currentImg.value = (Number(index) + count) % count
}

function scrollToDetailSection(key) {
  const targets = {
    basics: basicsSectionRef.value,
    parameters: parametersSectionRef.value,
  }
  targets[key]?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

const archiveParameterRows = computed(() => {
  const rows = Array.isArray(product.value?.archive_parameters) ? product.value.archive_parameters : []
  return rows.map((row, index) => ({
    id: row?.id || index + 1,
    scheme: String(row?.scheme || '').trim(),
    tender: String(row?.tender || '').trim(),
    bid: String(row?.bid || '').trim(),
  })).filter(row => row.scheme || row.tender || row.bid)
})

const optionalProductSummary = computed(() => {
  const rows = optionalProductDisplayRows(product.value || {})
  return rows.length ? rows.map(row => row.label).join('\n') : '未选择'
})

const parameterParts = (item) => {
  const text = String(item || '').trim()
  const separator = text.indexOf('：') >= 0 ? text.indexOf('：') : text.indexOf(':')
  if (separator <= 0) return null
  return { label: `${text.slice(0, separator + 1)} `, value: text.slice(separator + 1).trim() }
}

const statusText = computed(() => {
  if (!product.value) return ''
  if (product.value.converted) return '已转正式库'
  if (product.value.conversion_status === 'pending') return '待审批'
  if (product.value.conversion_status === 'rejected') return '已驳回'
  return '临时商品'
})

function fmtTime(d) {
  if (!d) return '--'
  const t = new Date(d)
  if (Number.isNaN(t.getTime())) return String(d).substring(0, 16)
  return `${t.getFullYear()}年${t.getMonth() + 1}月${t.getDate()}日 ${String(t.getHours()).padStart(2, '0')}:${String(t.getMinutes()).padStart(2, '0')}`
}

function formatPrice(v) {
  if (v == null) return '0.00'
  return Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 2 })
}

async function loadProduct() {
  loading.value = true
  try {
    const res = await api.get(`/temp-products/${effectiveProductId.value}`)
    product.value = res.data || null
  } finally {
    loading.value = false
  }
}

function pickQuery() {
  const q = new URLSearchParams()
  q.set('pick', '1')
  q.set('solution_id', route.query.solution_id)
  q.set('room', route.query.room || '')
  q.set('opportunity_id', route.query.opportunity_id || '')
  q.set('project_scope', projectScope.value)
  return q
}

function goTempList() {
  if (!pickMode.value) {
    const query = {}
    for (const key of ['scope', 'q', 'status', 'category1', 'category2', 'category3', 'category4']) {
      if (route.query[key]) query[key] = route.query[key]
    }
    router.push({ path: '/temp-products', query })
    return
  }
  router.push(`/temp-products?${pickQuery().toString()}`)
}

function backToSolution() {
  const oppId = opportunityId.value || route.query.opportunity_id
  const solId = solutionId.value || route.query.solution_id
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
  return targetRoom.value === '未分组' ? null : targetRoom.value
}

async function loadSolutionContext() {
  if (!pickMode.value || !solutionId.value) {
    solutionInfo.value = null
    return
  }
  const res = await api.get(`/solutions/${solutionId.value}`)
  solutionInfo.value = res.data
}

function tempSnapshot(p) {
  return {
    name: p.name,
    full_name: p.full_name || '',
    kingdee_code: p.kingdee_code || '',
    lifecycle: p.lifecycle || '',
    packaging_method: p.packaging_method || '',
    configuration_info: p.configuration_info || '',
    package_size: normalizeTempProductPackageSize(p.package_size),
    gross_weight: normalizeTempProductGrossWeight(p.gross_weight),
    optional_product_archive_ids: normalizeOptionalProductArchiveIds(p.optional_product_archive_ids),
    model: p.model || '',
    brand: p.brand || '',
    category: p.category || '',
    temp_product_type: p.product_type || '',
    category_path: Array.isArray(p.category_path) ? [...p.category_path] : [],
    primary_category_name: p.primary_category_name || '',
    target_category_id: p.target_category_id || null,
    target_mall_catalog_id: p.target_mall_catalog_id || null,
    unit: p.unit || '台',
    guide_price: p.guide_price || 0,
    cost_price: p.cost_price || 0,
    archive_parameters: Array.isArray(p.archive_parameters) ? p.archive_parameters : [],
    customization_config: p.customization_config || null,
    image_url: allImages.value[0] || '',
    temp_product_id: p.id,
    converted_product_id: p.converted_product_id || null,
  }
}

async function pickProduct() {
  if (!product.value || !pickMode.value) return
  if (isHistoryPick.value) {
    ElMessage.info('历史项目不支持加入当前教室')
    return
  }
  picking.value = true
  try {
    await api.post('/solution-items', {
      solution_id: Number(route.query.solution_id),
      quantity: 1,
      unit_price: product.value.guide_price || 0,
      discount: 1.0,
      cost_price: product.value.cost_price || 0,
      classroom_type: targetClassroomPayload(),
      snapshot_json: tempSnapshot(product.value),
    })
    ElMessage.success('已加入当前教室')
    await loadSolutionContext()
  } finally {
    picking.value = false
  }
}

watch(
  () => [route.query.solution_id, route.query.room, route.query.project_scope],
  () => loadSolutionContext(),
)

onMounted(() => {
  loadProduct()
  loadSolutionContext()
  nextTick(() => {
    quickNavTarget.value = tempDetailRef.value?.closest('.el-drawer') || tempDetailRef.value
  })
})
</script>

<style scoped>
.temp-detail {
  position: relative;
  width: 100%;
  min-height: 100%;
  --accent: #2563eb;
  --accent-dark: #1d4ed8;
  --accent-soft: #f8fafc;
  --accent-border: #e2e8f0;
  --text-main: #111827;
  --text-sub: #64748b;
  --danger: #e11d48;
  --shadow: 0 1px 2px rgba(15, 23, 42, 0.05);
}

.temp-product-quick-nav {
  position: absolute;
  left: -88px;
  top: 96px;
  z-index: 1;
  display: flex;
  width: 112px;
  flex-direction: column;
  gap: 8px;
}

.temp-product-quick-nav button {
  display: flex;
  min-height: 34px;
  width: 100%;
  align-items: center;
  gap: 7px;
  padding: 0 12px;
  border: 1px solid #bfdbfe;
  border-right: 0;
  border-radius: 8px 0 0 8px;
  background: rgba(255, 255, 255, 0.96);
  color: #1d4ed8;
  font: inherit;
  font-size: 12px;
  font-weight: 800;
  line-height: 1;
  cursor: pointer;
  box-shadow: 0 8px 18px rgba(15, 23, 42, 0.12);
  transition: transform 160ms ease, background 160ms ease, border-color 160ms ease, color 160ms ease, box-shadow 160ms ease;
}

.temp-product-quick-nav button:hover,
.temp-product-quick-nav button:focus-visible {
  border-color: #2563eb;
  background: #2563eb;
  color: #fff;
  outline: none;
  box-shadow: 0 12px 24px rgba(37, 99, 235, 0.22);
}

.temp-product-quick-nav span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.top-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 14px;
}

.top-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.top-actions .el-button {
  border-radius: 7px;
  font-weight: 800;
}

.top-actions .el-button--primary {
  background: var(--accent);
  border-color: var(--accent);
}

.pick-context-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 12px 14px;
  margin-bottom: 14px;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  background: #fff;
  box-shadow: var(--shadow);
}

.context-path {
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.context-chip {
  min-width: 0;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: var(--text-sub);
}

.context-chip small {
  color: #94a3b8;
  font-size: 11px;
  font-weight: 800;
}

.context-chip strong {
  max-width: 180px;
  overflow: hidden;
  color: var(--text-main);
  font-size: 13px;
  font-weight: 900;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.context-chip .el-icon {
  color: #cbd5e1;
}

.context-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.context-actions :deep(.el-button) {
  margin-left: 0;
  border-radius: 7px;
  font-weight: 800;
}

.review-panel {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 14px 16px;
  margin-bottom: 14px;
  border: 1px solid #fed7aa;
  border-radius: 8px;
  background: #f8fafc;
  box-shadow: var(--shadow);
}

.review-copy {
  min-width: 0;
}

.review-title {
  display: flex;
  align-items: center;
  gap: 7px;
  color: #9a3412;
  font-size: 15px;
  font-weight: 900;
}

.review-copy p {
  margin: 6px 0 0;
  color: #475569;
  font-size: 13px;
  line-height: 1.55;
}

.review-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.review-actions .el-button {
  border-radius: 7px;
  font-weight: 800;
}

.detail-main {
  display: grid;
  grid-template-columns: minmax(320px, 460px) minmax(0, 1fr);
  gap: 24px;
  margin-bottom: 12px;
  padding: 20px;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  background: #fff;
  box-shadow: var(--shadow);
}

.gallery-panel,
.info-panel {
  background: #fff;
  border: 0;
  border-radius: 0;
  box-shadow: none;
}

.detail-sections {
  display: grid;
  gap: 12px;
}

.detail-section {
  overflow: hidden;
  scroll-margin-top: 12px;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  background: #fff;
  box-shadow: var(--shadow);
}

.detail-section-head {
  display: flex;
  min-height: 48px;
  align-items: center;
  padding: 0 18px;
  border-bottom: 1px solid #e2e8f0;
}

.detail-section-title {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
  color: var(--accent);
}

.detail-section-title > span {
  width: 4px;
  height: 18px;
  flex: 0 0 4px;
  border-radius: 2px;
  background: var(--accent);
}

.detail-section-title h2 {
  margin: 0;
  color: #1e293b;
  font-size: 16px;
  font-weight: 650;
  line-height: 1.3;
}

.detail-section-body {
  padding: 18px;
}

.gallery-panel {
  min-width: 0;
  padding: 0;
}

.gallery-main {
  position: relative;
  aspect-ratio: 4 / 3;
  overflow: hidden;
  border: 1px solid #eef2f7;
  border-radius: 6px;
  background: #fff;
}

.gallery-main-arrow {
  position: absolute;
  z-index: 2;
  top: 50%;
  display: inline-flex;
  width: 34px;
  height: 52px;
  align-items: center;
  justify-content: center;
  padding: 0;
  transform: translateY(-50%);
  border: 1px solid rgba(255, 255, 255, 0.72);
  border-radius: 7px;
  color: #1e3a5f;
  background: rgba(255, 255, 255, 0.84);
  box-shadow: 0 4px 14px rgba(15, 23, 42, 0.14);
  cursor: pointer;
  transition: background 0.18s, color 0.18s, box-shadow 0.18s;
}

.gallery-main-arrow:hover {
  color: #1d4ed8;
  background: #fff;
  box-shadow: 0 6px 18px rgba(15, 23, 42, 0.2);
}

.gallery-main-arrow.is-left { left: 12px; }
.gallery-main-arrow.is-right { right: 12px; }

.gallery-img {
  width: 100%;
  height: 100%;
}

.gallery-pl {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #94a3b8;
  background: #f1f5f9;
}

.gallery-thumbs {
  display: flex;
  gap: 8px;
  margin-top: 12px;
  overflow-x: auto;
}

.gallery-thumb {
  width: 58px;
  height: 58px;
  padding: 0;
  border: 2px solid transparent;
  border-radius: 8px;
  overflow: hidden;
  background: #fff;
  cursor: pointer;
}

.gallery-thumb :deep(.el-image) {
  width: 100%;
  height: 100%;
}

.gallery-thumb.on {
  border-color: var(--accent);
}

.info-panel {
  min-width: 0;
  padding: 2px 0 0 24px;
  border-left: 1px solid #eef2f7;
}

.status-line {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 800;
  margin-bottom: 12px;
}

.status-badge {
  padding: 4px 10px;
  border-radius: 999px;
  color: #fff;
  background: var(--accent);
  font-weight: 900;
}

.status-badge.converted {
  background: #475569;
}

.status-badge.pending {
  background: #b45309;
}

.status-badge.rejected {
  background: #be123c;
}

.info-head h1 {
  margin: 0;
  color: var(--text-main);
  font-size: 24px;
  font-weight: 750;
  line-height: 1.28;
}

.product-full-name {
  margin: 8px 0 0;
  color: var(--text-sub);
  font-size: 14px;
  line-height: 1.55;
}

.info-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  margin-top: 14px;
}

.info-tags span {
  padding: 5px 10px;
  border-radius: 5px;
  color: #475569;
  background: #f1f5f9;
  border: 0;
  font-size: 12px;
  font-weight: 600;
}

.price-box {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 18px;
}

.price-box div {
  padding: 14px;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
  background: #fbfdff;
}

.price-box span {
  display: block;
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 800;
  margin-bottom: 8px;
}

.price-box strong {
  color: var(--danger);
  font-size: 24px;
  font-weight: 900;
  font-family: 'SF Mono', 'Cascadia Code', 'Consolas', monospace;
}

.price-box strong.cost {
  color: var(--text-main);
}

.price-box strong.muted {
  color: #94a3b8;
  font-size: 18px;
}

.sku-block {
  margin-top: 18px;
}

.sku-row {
  display: grid;
  grid-template-columns: 92px minmax(0, 1fr);
  gap: 12px;
  align-items: start;
  margin-bottom: 12px;
}

.sku-title {
  color: var(--text-sub);
  font-size: 13px;
  font-weight: 900;
  padding-top: 8px;
}

.sku-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.sku-pill {
  padding: 7px 14px;
  border-radius: 999px;
  color: var(--accent-dark);
  background: var(--accent-soft);
  border: 1px solid var(--accent-border);
  font-size: 13px;
  font-weight: 800;
}

.rich-text {
  color: #334155;
  font-size: 14px;
  line-height: 1.85;
  white-space: pre-wrap;
}

.archive-parameter-table {
  overflow: hidden;
  border: 1px solid #dbe4f0;
  border-radius: 8px;
  counter-reset: scheme-parameter tender-parameter bid-parameter;
}

.archive-parameter-columns,
.archive-parameter-row {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.archive-parameter-columns {
  background: #f8fafc;
  color: #475569;
  font-size: 13px;
}

.archive-parameter-columns strong,
.archive-parameter-row > div {
  min-width: 0;
  padding: 12px 14px;
}

.archive-parameter-row {
  color: #334155;
  font-size: 14px;
  line-height: 1.75;
  white-space: pre-wrap;
  word-break: break-word;
}

.parameter-list {
  margin: 0;
  padding: 0;
  white-space: normal;
  list-style: none;
}

.parameter-list li {
  position: relative;
  margin: 0 0 2px;
  padding: 4px 0 4px 30px;
  color: #334155;
  line-height: 1.45;
}

.parameter-list.is-scheme li { counter-increment: scheme-parameter; }
.parameter-list.is-tender li { counter-increment: tender-parameter; }
.parameter-list.is-bid li { counter-increment: bid-parameter; }

.parameter-list li:last-child { margin-bottom: 0; }

.parameter-list li::before {
  position: absolute;
  top: 4px;
  left: 4px;
  display: inline-flex;
  width: 18px;
  height: 18px;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: #e8f1ff;
  color: #2563eb;
  font-size: 11px;
  font-weight: 700;
  line-height: 1;
}

.parameter-list.is-scheme li::before { content: counter(scheme-parameter); }
.parameter-list.is-tender li::before { content: counter(tender-parameter); }
.parameter-list.is-bid li::before { content: counter(bid-parameter); }

.parameter-list li strong {
  color: #1e3a5f;
  font-weight: 700;
}

.internal-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 24px;
}

.internal-item {
  min-width: 0;
  padding: 11px 2px 13px;
  border: 0;
  border-bottom: 1px solid #edf1f6;
  border-radius: 0;
  background: #fff;
}

.internal-item.wide {
  grid-column: 1 / -1;
}

.internal-item span {
  display: block;
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 800;
  margin-bottom: 7px;
}

.internal-item strong {
  color: var(--text-main);
  font-size: 14px;
  font-weight: 800;
  line-height: 1.55;
  white-space: pre-wrap;
}

@media (max-width: 900px) {
  .temp-product-quick-nav {
    left: 10px;
    right: 10px;
    top: 64px;
    width: auto;
    flex-direction: row;
    gap: 6px;
    padding: 6px;
    box-sizing: border-box;
    border-bottom: 1px solid #dbe4f0;
    background: rgba(241, 245, 249, 0.96);
  }

  .temp-product-quick-nav button {
    width: auto;
    flex: 1;
    justify-content: center;
    border-right: 1px solid #bfdbfe;
    border-radius: 7px;
  }

  .detail-main {
    grid-template-columns: 1fr;
    gap: 18px;
    padding: 14px;
  }

  .info-panel {
    padding: 18px 0 0;
    border-top: 1px solid #eef2f7;
    border-left: 0;
  }

  .archive-parameter-columns,
  .archive-parameter-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 640px) {
  .top-bar {
    align-items: stretch;
    flex-direction: column;
    gap: 10px;
  }

  .top-actions {
    justify-content: flex-end;
    flex-wrap: wrap;
  }

  .pick-context-strip {
    align-items: stretch;
    flex-direction: column;
  }

  .context-actions {
    justify-content: flex-end;
    flex-wrap: wrap;
  }

  .review-panel {
    align-items: stretch;
    flex-direction: column;
  }

  .review-actions {
    justify-content: flex-end;
  }

  .price-box,
  .internal-grid {
    grid-template-columns: 1fr;
  }

  .archive-parameter-columns,
  .archive-parameter-row {
    grid-template-columns: 1fr;
  }

  .sku-row {
    grid-template-columns: 1fr;
    gap: 6px;
  }
}
@media (max-width: 720px) { .desktop-product-type { display: none; } }
</style>
