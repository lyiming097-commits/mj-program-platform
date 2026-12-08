<script setup>
import { computed, reactive, ref, onBeforeUnmount, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { ElMessage } from 'element-plus'
import RouteDrawer from './RouteDrawer.vue'
import ProductDetail from '../pages/ProductDetail.vue'
import { brandSeriesSelections } from '../utils/brandSeries'
import { productDisplayPrice } from '../utils/priceDisplay'
import { confirmDiscardChanges } from '../utils/unsavedChanges'

const props = defineProps({
  series: { type: Object, required: true },
  submitProduct: { type: Function, default: null },
  submitLabel: { type: String, default: '选择设备' },
  initialSelectedIds: { type: Array, default: () => [] },
})
const emit = defineEmits(['close', 'confirm', 'dirty-change', 'busy-change'])
const selected = reactive({})
for (const product of props.series.series_products) selected[product.id] = props.initialSelectedIds.map(Number).includes(Number(product.id))
const completed = ref(new Set())
const busy = ref(false)
const error = ref('')
const closing = ref(false)
const detailProduct = ref(null)
const selections = computed(() => brandSeriesSelections(props.series, Object.keys(selected).filter(id => selected[id])))
const pending = computed(() => selections.value.filter(row => !completed.value.has(Number(row.product.id))))
const prices = computed(() => selections.value.map(row => productDisplayPrice(row.product)))
const missingPrices = computed(() => prices.value.some(price => price === null))
const total = computed(() => prices.value.reduce((sum, price) => sum + (price ?? 0), 0))
const dirty = computed(() => props.submitProduct ? pending.value.length > 0 : JSON.stringify(selections.value.map(row => Number(row.product.id)).sort()) !== JSON.stringify(props.initialSelectedIds.map(Number).sort()))
const money = value => Number(value).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
watch(dirty, value => emit('dirty-change', value), { immediate: true })
watch(busy, value => emit('busy-change', value))

async function requestClose() {
  if (await canClose()) closing.value = true
}
async function submit() {
  if (busy.value || (props.submitProduct ? !pending.value.length : !selections.value.length && !props.initialSelectedIds.length)) return
  error.value = ''
  if (!props.submitProduct) {
    emit('confirm', selections.value)
    closing.value = true
    return
  }
  busy.value = true
  try {
    for (const row of pending.value) {
      await props.submitProduct(row)
      completed.value = new Set([...completed.value, Number(row.product.id)])
    }
    ElMessage.success(`${selections.value.length}项设备已加入`)
    closing.value = true
  } catch (cause) {
    error.value = `${completed.value.size ? `已有${completed.value.size}项加入成功。` : ''}${cause?.response?.data?.message || cause?.message || '加入失败'}；重试将只处理尚未成功的设备。`
  } finally { busy.value = false }
}
function beforeUnload(event) {
  if (!dirty.value && !busy.value) return
  event.preventDefault()
  event.returnValue = ''
}
onBeforeRouteLeave(async () => {
  if (busy.value) return false
  return !dirty.value || await confirmDiscardChanges({ title: '是否放弃修改' })
})
window.addEventListener('beforeunload', beforeUnload)
onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', beforeUnload)
  emit('dirty-change', false)
  emit('busy-change', false)
})
async function canClose() {
  if (busy.value) return false
  if (dirty.value && !await confirmDiscardChanges({ title: '是否放弃修改', message: '当前未加入的设备选择将不会保留。' })) return false
  return true
}
defineExpose({ canClose, discard: () => { if (!busy.value) { for (const id of Object.keys(selected)) delete selected[id]; closing.value = true } } })
</script>

<template>
  <RouteDrawer :title="series.name" size="72%" :level="2" :closing="closing" @close="requestClose" @closed="emit('close')">
    <section class="brand-series-picker" :aria-label="`${series.name}选配`" :aria-busy="busy">
      <p class="series-context">{{ series.category_path?.join(' / ') }} · {{ series.series_products.length }}项设备</p>
      <p class="series-instructions">每项数量为1，均为非必选，可分别选择或取消。</p>
      <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon role="alert" />
      <fieldset v-for="product in series.series_products" :key="product.id" class="series-option" :disabled="busy || completed.has(Number(product.id))">
        <legend>{{ product.name }} <span>非必选</span></legend>
        <div class="series-option-info">
          <span>{{ product.model || '暂无型号' }} · {{ product.brand }} · 1{{ product.unit || '件' }}</span>
          <button type="button" class="series-detail-link" :disabled="busy" :aria-label="`查看${product.name} ${product.model || ''}资料`" @click="detailProduct = product">查看资料</button>
        </div>
        <el-radio-group v-model="selected[product.id]" :disabled="busy || completed.has(Number(product.id))" :aria-label="`${product.name} ${product.model || ''}选配`">
          <el-radio-button :value="false">不选</el-radio-button>
          <el-radio-button :value="true">
            {{ product.name }} · {{ productDisplayPrice(product) === null ? '暂无标价' : `¥${money(productDisplayPrice(product))}` }}
          </el-radio-button>
        </el-radio-group>
        <span v-if="completed.has(Number(product.id))" class="series-completed" role="status">已加入</span>
      </fieldset>
      <div class="series-footer">
        <div aria-live="polite">
          <span>已选 {{ selections.length }} 项</span>
          <strong v-if="!missingPrices">合计 ¥{{ money(total) }}</strong>
          <strong v-else>已标价合计 ¥{{ money(total) }}，部分设备暂无标价</strong>
        </div>
        <el-button type="primary" :loading="busy" :disabled="submitProduct ? !pending.length : !selections.length && !initialSelectedIds.length" @click="submit">{{ submitLabel }}</el-button>
      </div>
    </section>
    <RouteDrawer v-if="detailProduct" :title="detailProduct.name" size="86%" :level="3" @close="detailProduct = null">
      <ProductDetail :product-id="detailProduct.id" embedded view-only />
    </RouteDrawer>
  </RouteDrawer>
</template>

<style scoped>
.brand-series-picker { --series-gap: 16px; display: grid; gap: var(--series-gap); padding: var(--series-gap); color: var(--el-text-color-primary); }
.series-context, .series-instructions { margin: 0; color: var(--el-text-color-secondary); font-size: var(--el-font-size-base); }
.series-option { margin: 0; padding: var(--series-gap); border: 1px solid var(--el-border-color-light); border-radius: var(--el-border-radius-base); min-width: 0; }
.series-option legend { font-weight: 600; padding: 0 4px; }
.series-option legend span, .series-option-info { color: var(--el-text-color-secondary); font-size: var(--el-font-size-small); font-weight: normal; }
.series-option-info { display: flex; justify-content: space-between; gap: var(--series-gap); margin-bottom: var(--series-gap); }
.series-detail-link { border: 0; background: transparent; color: var(--el-color-primary); cursor: pointer; font: inherit; }
.series-option :deep(.el-radio-group) { max-width: 100%; }
.series-option :deep(.el-radio-button__inner) { white-space: normal; line-height: 1.5; }
.series-completed { margin-left: var(--series-gap); color: var(--el-color-success); }
.series-footer { position: sticky; bottom: 0; background: var(--el-bg-color); border-top: 1px solid var(--el-border-color-light); padding: var(--series-gap) 0; display: flex; align-items: center; justify-content: space-between; gap: var(--series-gap); }
.series-footer > div { display: grid; gap: 4px; }
</style>
