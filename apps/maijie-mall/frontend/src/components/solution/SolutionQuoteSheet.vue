<template>
  <section class="quote-sheet">
    <header class="sheet-header">
      <div>
        <h2>{{ productBusiness ? '产品报价单' : '项目报价单' }}</h2>
      </div>
      <strong>共 {{ rows.length }} 项</strong>
    </header>
    <div class="quote-meta">
      <div class="project-meta"><span>报价项目</span><strong>{{ projectName || '--' }}</strong></div>
      <div><span>报价人</span><strong>{{ quoteUser || '--' }}</strong></div>
      <div><span>报价日期</span><strong>{{ quoteDate }}</strong></div>
      <div class="quote-unit-line">
        <span>报价单位（章）</span>
        <el-radio-group :model-value="selectedQuoteUnit" :disabled="readonly" @change="$emit('update:quoteUnits', $event)">
          <el-radio-button v-for="unit in unitOptions" :key="unit" :value="unit">{{ unit }}</el-radio-button>
        </el-radio-group>
      </div>
    </div>

    <div class="quote-list">
      <article v-for="(row, index) in rows" :key="row.key" class="quote-row">
        <div class="row-main">
          <span class="row-index">{{ index + 1 }}</span>
          <div class="quote-image">
            <el-image v-if="row.image" :src="row.image" fit="cover" />
            <span v-else>暂无图片</span>
          </div>
          <div class="product-copy">
            <strong>{{ row.name }}</strong>
            <span>{{ row.brand }} · {{ row.model }}</span>
          </div>
          <span class="custom-tag" :class="{ active: row.customized }">定制 {{ row.customized ? '是' : '否' }}</span>
        </div>
        <div class="row-values">
          <div><span>数量</span><strong>{{ formatQuantity(row.quantity) }} {{ row.unit }}</strong></div>
          <div><span>单价（元）</span><strong>{{ row.unitPrice == null ? '--' : `¥${formatMoney(row.unitPrice)}` }}</strong></div>
          <div class="row-total"><span>合价（元）</span><strong>{{ row.total == null ? '--' : `¥${formatMoney(row.total)}` }}</strong></div>
        </div>
        <div v-if="row.remark" class="row-remark"><span>备注</span><p>{{ row.remark }}</p></div>
      </article>
      <div v-if="!rows.length" class="empty-cell">暂无产品</div>
    </div>

    <footer class="quote-total">
      <div class="quote-total-copy">
        <span>{{ productBusiness ? '产品销售合计' : '产品明细合计' }}</span>
        <small v-if="auxiliaryTotal > 0">含我方承担辅助费用 ¥{{ formatMoney(auxiliaryTotal) }}</small>
      </div>
      <strong>¥{{ formatMoney(grandTotal) }}</strong>
    </footer>
  </section>
</template>

<script setup>
import { computed } from 'vue'
import { sortSolutionItems } from '../../utils/solutionItemSorting'
import { formatProductQuantity } from '../../utils/productQuantity'

const props = defineProps({
  items: { type: Array, default: () => [] },
  roomCounts: { type: Object, default: () => ({}) },
  productBusiness: Boolean,
  projectName: { type: String, default: '' },
  quoteUser: { type: String, default: '' },
  quoteUnits: { type: Array, default: () => [] },
  auxiliaryTotal: { type: Number, default: 0 },
  readonly: Boolean,
  preserveOrder: Boolean,
})
defineEmits(['update:quoteUnits'])

const unitOptions = ['迈杰', '优学', '宝诺']
const quoteDate = new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date())
const selectedQuoteUnit = computed(() => {
  const values = Array.isArray(props.quoteUnits) ? props.quoteUnits : []
  return values.find(unit => unitOptions.includes(String(unit || '').trim())) || ''
})

function number(value) {
  const result = Number(value)
  return Number.isFinite(result) ? result : 0
}

function text(value, fallback = '--') {
  return String(value ?? '').trim() || fallback
}

function imageOf(snapshot) {
  if (snapshot.image_url) return snapshot.image_url
  const first = Array.isArray(snapshot.images) ? snapshot.images[0] : null
  return typeof first === 'string' ? first : first?.url || ''
}

const rows = computed(() => (props.preserveOrder ? props.items : sortSolutionItems(props.items)).map((item, index) => {
  const snapshot = item.snapshot_json || {}
  const roomCount = props.productBusiness ? 1 : Math.max(number(props.roomCounts[item.classroom_type || '未分组']) || 1, 1)
  const quantity = number(item.quantity) * roomCount
  const hasActualPrice = item.actual_factory_unit_price !== null && item.actual_factory_unit_price !== undefined && item.actual_factory_unit_price !== ''
  const unitPrice = props.productBusiness && !hasActualPrice
    ? null
    : number(item.actual_factory_unit_price ?? item.dealer_unit_price)
  return {
    key: item.lineage_key || item.id || index,
    name: text(snapshot.name || item.product_name, '未命名产品'),
    brand: text(snapshot.brand), model: text(snapshot.model), unit: text(snapshot.unit, '件'),
    image: imageOf(snapshot), quantity, unitPrice, total: unitPrice == null ? null : quantity * unitPrice,
    customized: Boolean(snapshot.quote_customization?.enabled), remark: item.remark || '',
  }
}))

const grandTotal = computed(() => rows.value.reduce((sum, row) => sum + (row.total || 0), 0) + number(props.auxiliaryTotal))
const formatMoney = value => number(value).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const formatQuantity = value => formatProductQuantity(value)
</script>

<style scoped>
.quote-sheet { width: 100%; min-width: 0; overflow: hidden; color: #1e293b; background: #fff; }
.sheet-header { min-height: 72px; display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 14px 16px; border-bottom: 1px solid #e2e8f0; background: #f8fafc; }
.sheet-header h2 { margin: 0; font-size: 18px; letter-spacing: 0; }
.sheet-header > strong { flex: 0 0 auto; padding: 5px 8px; border-radius: 5px; color: #475569; background: #e9eef5; font-size: 11px; }
.quote-meta { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); padding: 12px 16px; gap: 10px 16px; border-bottom: 1px solid #e2e8f0; }
.quote-meta > div { min-width: 0; }
.quote-meta span { display: block; color: #64748b; font-size: 10px; }
.quote-meta strong { display: block; margin-top: 3px; overflow-wrap: anywhere; color: #1e293b; font-size: 12px; }
.project-meta, .quote-unit-line { grid-column: 1 / -1; }
.quote-unit-line :deep(.el-radio-group) { display: flex; flex-wrap: wrap; gap: 4px 8px; margin-top: 4px; }
.quote-unit-line :deep(.el-radio-button__inner) { padding: 5px 10px; }
.quote-list { display: grid; }
.quote-row { min-width: 0; padding: 13px 16px; border-bottom: 1px solid #e2e8f0; }
.row-main { min-width: 0; display: grid; grid-template-columns: 22px 46px minmax(0, 1fr) auto; align-items: center; gap: 9px; }
.row-index { color: #94a3b8; font-size: 11px; text-align: center; }
.quote-image { width: 46px; height: 46px; display: grid; place-items: center; overflow: hidden; border: 1px solid #e2e8f0; border-radius: 6px; color: #94a3b8; background: #f1f5f9; font-size: 9px; text-align: center; }
.quote-image :deep(.el-image) { width: 100%; height: 100%; }
.product-copy { min-width: 0; }
.product-copy strong, .product-copy span { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.product-copy strong { color: #1e293b; font-size: 13px; }
.product-copy span { margin-top: 3px; color: #64748b; font-size: 10px; }
.custom-tag { flex: 0 0 auto; padding: 4px 6px; border-radius: 4px; color: #64748b; background: #f1f5f9; font-size: 10px; font-weight: 700; }
.custom-tag.active { color: #1d4ed8; background: #eff6ff; }
.row-values { display: grid; grid-template-columns: 0.8fr 1fr 1.2fr; gap: 8px; margin: 11px 0 0 77px; }
.row-values > div { min-width: 0; padding: 7px 8px; border-radius: 5px; background: #f8fafc; }
.row-values span, .row-values strong { display: block; }
.row-values span { color: #64748b; font-size: 9px; }
.row-values strong { margin-top: 3px; overflow: hidden; color: #334155; font-size: 11px; font-variant-numeric: tabular-nums; text-overflow: ellipsis; white-space: nowrap; }
.row-values .row-total { background: #eff6ff; }
.row-values .row-total strong { color: #1d4ed8; }
.row-remark { display: grid; grid-template-columns: 34px minmax(0, 1fr); gap: 6px; margin: 8px 0 0 77px; color: #64748b; font-size: 10px; }
.row-remark p { margin: 0; overflow-wrap: anywhere; color: #475569; }
.empty-cell { min-height: 100px; display: grid; place-items: center; color: #94a3b8; font-size: 12px; }
.quote-total { min-height: 62px; display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 16px; background: #f8fafc; }
.quote-total-copy { display: flex; align-items: baseline; gap: 8px; }
.quote-total span { color: #475569; font-size: 12px; font-weight: 700; }
.quote-total small { color: #71839a; font-size: 10px; }
.quote-total strong { color: #1d4ed8; font-size: 19px; font-variant-numeric: tabular-nums; }
@media (max-width: 520px) {
  .quote-meta { grid-template-columns: 1fr; }
  .quote-meta > div { grid-column: 1; }
  .row-values, .row-remark { margin-left: 0; }
}
</style>
