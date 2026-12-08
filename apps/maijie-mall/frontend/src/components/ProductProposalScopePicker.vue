<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { PlatformSearchSelect } from '@platform-ui'
import { isNamedCategory } from '../utils/categoryDesktop'
import { apiGet } from '../api'

defineProps({ disabled: Boolean, error: { type: String, default: '' }, inputId: { type: String, required: true } })
const emit = defineEmits(['change'])
const mode = ref('category')
const selected = ref('')
const fourthSupported = ref(false)
const taxonomy = ref([])
const products = ref([])
const loading = ref(false)
const loadError = ref('')
let sequence = 0
const categories = computed(() => {
  const nodes = new Map()
  for (const row of taxonomy.value) {
    if (row.productCount != null && Number(row.productCount) <= 0) continue
    const path = []
    for (const level of ['productDomain', 'categoryA', 'categoryB', ...(fourthSupported.value ? ['levelFour'] : [])]) {
      if (!isNamedCategory(row[level])) break
      if (level === 'levelFour' && !(Number(row.productCount) > 0)) break
      path.push(row[level])
      const scope = { productScopeLevel: level, productDomain: path[0], categoryA: path[1] || '', categoryB: path[2] || '', ...(level === 'levelFour' ? { levelFour: path[3] } : {}), sourceId: 'product-category-proposals' }
      const value = JSON.stringify(scope)
      nodes.set(value, { value, label: path.join(' / '), scope })
    }
  }
  return [...nodes.values()]
})
const options = computed(() => mode.value === 'category' ? categories.value : products.value.map(item => ({
  value: String(item.product_archive_id), label: [item.name, item.model].filter(Boolean).join(' · '),
  scope: { productArchiveId: item.product_archive_id, sourceId: `product-card:archive-product:${item.product_archive_id}` },
})))
function change(value) {
  selected.value = value
  emit('change', options.value.find(item => item.value === String(value))?.scope || null)
}
function changeMode() { change('') }
async function load() {
  const current = ++sequence
  loading.value = true
  loadError.value = ''
  try {
    const response = await apiGet('/api/maijie-mall/product-requirements/scope-options')
    if (current !== sequence) return
    fourthSupported.value = response.data.fourthLevelProposals === true
    taxonomy.value = response.data.taxonomy
    products.value = response.data.products
  } catch (error) {
    if (current === sequence) loadError.value = error.message || '提议范围加载失败'
  } finally { if (current === sequence) loading.value = false }
}
onMounted(load)
onBeforeUnmount(() => { sequence += 1 })
</script>

<template>
  <fieldset class="proposal-scope" :disabled="disabled">
    <legend>提议范围 <span aria-hidden="true">*</span></legend>
    <div class="proposal-scope-modes">
      <label><input v-model="mode" type="radio" :name="`${inputId}-mode`" value="category" @change="changeMode" />按分类</label>
      <label><input v-model="mode" type="radio" :name="`${inputId}-mode`" value="product" @change="changeMode" />按具体产品</label>
    </div>
    <label :for="inputId">{{ mode === 'category' ? '产品分类' : '具体产品' }}</label>
    <PlatformSearchSelect :model-value="selected" :options="options" :input-id="inputId" :aria-label="mode === 'category' ? '产品分类' : '具体产品'"
      :placeholder="mode === 'category' ? '搜索并选择分类，例如讲台系列' : '搜索产品名称或型号'" :disabled="disabled || loading || Boolean(loadError)"
      :loading="loading" :invalid="Boolean(error)" :aria-describedby="error ? `${inputId}-error` : ''" :menu-z-index="3200" @update:model-value="change" />
    <p v-if="loadError" role="alert">{{ loadError }} <el-button link type="primary" :disabled="disabled" @click="load">重新加载范围</el-button></p>
    <p v-else-if="mode === 'category'" class="proposal-scope-hint">适用于该分类的共性问题，无需选择某一款产品。</p>
    <p v-if="error" :id="`${inputId}-error`" class="proposal-scope-error">{{ error }}</p>
  </fieldset>
</template>

<style scoped>
.proposal-scope { display: grid; gap: 10px; margin: 0; padding: 12px; border: 1px solid var(--el-border-color); border-radius: var(--el-border-radius-base); min-width: 0; font-size: 13px; }
.proposal-scope legend { font-weight: 600; }.proposal-scope legend span, .proposal-scope-error { color: var(--el-color-danger); }
.proposal-scope-modes { display: flex; gap: 20px; }.proposal-scope-modes label { display: flex; align-items: center; gap: 6px; }
.proposal-scope p { margin: 0; font-size: 12px; line-height: 1.6; }.proposal-scope-hint { color: var(--el-text-color-secondary); }
</style>
