<template>
  <section class="parameter-summary">
    <div class="parameter-overview">
      <div><span>产品种类</span><strong>{{ rows.length }}</strong></div>
      <div><span>参数条目</span><strong>{{ parameterCount }}</strong></div>
    </div>

    <div v-if="compact" class="compact-parameter-list">
      <article v-for="(row, index) in rows" :key="row.key" class="compact-parameter-row">
        <header>
          <span>{{ index + 1 }}</span>
          <div class="product-copy">
            <strong>{{ row.name }}</strong>
            <small>{{ [row.brand, row.model].filter(Boolean).join(' / ') || '暂无品牌型号' }}</small>
          </div>
        </header>
        <div class="compact-parameter-groups">
          <section>
            <strong>方案参数</strong>
            <ParameterList :values="row.scheme" />
          </section>
          <section>
            <strong>招标参数</strong>
            <ParameterList :values="row.tender" />
          </section>
          <section>
            <strong>投标参数</strong>
            <ParameterList :values="row.bid" />
          </section>
        </div>
      </article>
      <el-empty v-if="!rows.length" :image-size="56" description="方案中暂无产品参数" />
    </div>

    <div v-else class="parameter-table-wrap">
      <el-table
        :data="rows"
        border
        stripe
        table-layout="fixed"
        class="parameter-table"
        empty-text="方案中暂无产品参数"
      >
        <el-table-column type="index" label="#" width="48" align="center" fixed="left" />
        <el-table-column label="产品" width="220" fixed="left">
          <template #default="{ row }">
            <div class="product-copy">
              <strong>{{ row.name }}</strong>
              <span>{{ [row.brand, row.model].filter(Boolean).join(' / ') || '暂无品牌型号' }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="方案参数" min-width="260">
          <template #default="{ row }"><ParameterList :values="row.scheme" /></template>
        </el-table-column>
        <el-table-column label="招标参数" min-width="260">
          <template #default="{ row }"><ParameterList :values="row.tender" /></template>
        </el-table-column>
        <el-table-column label="投标参数" min-width="260">
          <template #default="{ row }"><ParameterList :values="row.bid" /></template>
        </el-table-column>
      </el-table>
    </div>
  </section>
</template>

<script setup>
import { computed, defineComponent, h } from 'vue'
import { sortSolutionItems } from '../../utils/solutionItemSorting'
import { splitParameterItems } from '../../utils/parameterText'

const props = defineProps({
  items: { type: Array, default: () => [] },
  compact: Boolean,
})

function text(value) {
  return String(value ?? '').trim()
}

function identityOf(item) {
  const snapshot = item.snapshot_json || {}
  if (item.product_id) return `product:${item.product_id}`
  if (snapshot.temp_product_id) return `temp:${snapshot.temp_product_id}`
  return `snapshot:${text(snapshot.name)}:${text(snapshot.model)}`
}

function splitParameter(value) {
  const source = text(value)
  return splitParameterItems(source)
}

function parameterRecords(snapshot) {
  if (snapshot.classroom_fixed_item && Object.prototype.hasOwnProperty.call(snapshot, 'project_parameter')) {
    return splitParameter(snapshot.project_parameter).map(value => ({ scheme: value, tender: '', bid: '' }))
  }
  const resolution = snapshot.import_parameter_resolution
  if (Array.isArray(resolution?.selected_items)) {
    const parameterType = ['scheme', 'tender', 'bid'].includes(resolution.compared_parameter_type)
      ? resolution.compared_parameter_type
      : 'scheme'
    return resolution.selected_items.flatMap(splitParameter).map(value => ({
      scheme: '',
      tender: '',
      bid: '',
      [parameterType]: value,
    }))
  }
  const records = Array.isArray(snapshot.archive_parameters) ? snapshot.archive_parameters : []
  if (records.length) return records
  if (text(snapshot.usage_guide)) return [{ scheme: snapshot.usage_guide, tender: '', bid: '' }]
  if (!text(snapshot.specs)) return []
  return [{ scheme: snapshot.specs, tender: '', bid: '' }]
}

function unique(values) {
  return [...new Set(values.flatMap(value => (
    Array.isArray(value) ? value.flatMap(splitParameter) : splitParameter(value)
  )))]
}

function parameterParts(value) {
  const source = text(value)
  const separator = source.indexOf('：') >= 0 ? source.indexOf('：') : source.indexOf(':')
  if (separator <= 0) return null
  return {
    label: `${source.slice(0, separator + 1)} `,
    value: source.slice(separator + 1).trim(),
  }
}

const rows = computed(() => {
  const grouped = new Map()
  for (const item of sortSolutionItems(props.items)) {
    const snapshot = item.snapshot_json || {}
    const key = identityOf(item)
    if (!grouped.has(key)) {
      grouped.set(key, {
        key,
        name: text(snapshot.name) || item.product_name || '未命名产品',
        brand: text(snapshot.brand),
        model: text(snapshot.model),
        scheme: [],
        tender: [],
        bid: [],
      })
    }
    const row = grouped.get(key)
    const records = parameterRecords(snapshot)
    row.scheme = unique([row.scheme, ...records.map(record => record?.scheme)])
    row.tender = unique([row.tender, ...records.map(record => record?.tender)])
    row.bid = unique([row.bid, ...records.map(record => record?.bid)])
  }
  return [...grouped.values()]
})

const parameterCount = computed(() => rows.value.reduce(
  (sum, row) => sum + row.scheme.length + row.tender.length + row.bid.length,
  0,
))

const ParameterList = defineComponent({
  props: { values: { type: Array, default: () => [] } },
  setup(parameterProps) {
    return () => parameterProps.values.length
      ? h('ol', { class: 'parameter-list' }, parameterProps.values.map(value => {
        const parts = parameterParts(value)
        return h('li', parts ? [h('strong', parts.label), parts.value] : value)
      }))
      : h('span', { class: 'empty-parameter' }, '暂无参数')
  },
})
</script>

<style scoped>
.parameter-summary { padding: 0 18px 20px; }
.parameter-overview { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin-bottom: 12px; }
.parameter-overview > div { min-height: 64px; display: flex; align-items: baseline; gap: 8px; padding: 13px 15px; border: 1px solid #dfe7f0; border-radius: 7px; background: #f8fafc; }
.parameter-overview span { color: #64748b; font-size: 12px; }
.parameter-overview strong { color: #172033; font-size: 22px; }
.parameter-table-wrap { overflow: hidden; border: 1px solid #dce5ef; border-radius: 8px; }
.parameter-table { width: 100%; --el-table-header-bg-color: #f5f8fb; --el-table-header-text-color: #52657c; --el-table-border-color: #e2e9f0; }
.compact-parameter-list { overflow: hidden; border: 1px solid #dce5ef; border-radius: 8px; background: #fff; }
.compact-parameter-row { padding: 14px; border-bottom: 1px solid #dfe7f0; }
.compact-parameter-row:last-child { border-bottom: 0; }
.compact-parameter-row > header { display: grid; grid-template-columns: 24px minmax(0, 1fr); align-items: start; gap: 8px; padding-bottom: 10px; border-bottom: 1px solid #edf1f5; }
.compact-parameter-row > header > span { color: #8a99ad; font-size: 12px; text-align: center; }
.compact-parameter-groups { margin-left: 32px; }
.compact-parameter-groups section { display: grid; grid-template-columns: 76px minmax(0, 1fr); gap: 8px; padding: 10px 0; border-bottom: 1px dashed #e5eaf0; }
.compact-parameter-groups section:last-child { border-bottom: 0; padding-bottom: 0; }
.compact-parameter-groups section > strong { color: #52657c; font-size: 11px; }
.compact-parameter-groups :deep(.parameter-list) { margin-top: -3px; }
.product-copy { min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.product-copy strong, .product-copy span, .product-copy small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.product-copy strong { color: #243247; font-size: 13px; }
.product-copy span { color: #74859a; font-size: 11px; }
.product-copy small { color: #2563eb; font-size: 11px; }
:deep(.parameter-list) { margin: 0; padding-left: 24px; color: #334155; font-size: 12px; line-height: 1.65; }
:deep(.parameter-list li) { padding: 3px 0 3px 3px; border-bottom: 1px dashed #e5eaf0; white-space: normal; word-break: break-word; }
:deep(.parameter-list li:last-child) { border-bottom: 0; }
:deep(.parameter-list li strong) { color: #172033; font-weight: 750; }
:deep(.empty-parameter) { color: #94a3b8; font-size: 12px; }
@media (max-width: 560px) {
  .parameter-summary { padding-inline: 12px; }
  .compact-parameter-groups { margin-left: 0; }
  .compact-parameter-groups section { grid-template-columns: 1fr; gap: 5px; }
}
</style>
