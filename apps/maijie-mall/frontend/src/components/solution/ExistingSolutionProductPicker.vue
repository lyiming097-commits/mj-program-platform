<script setup>
import { computed, ref, shallowRef, watch } from 'vue'
import { Check, PictureFilled, Plus, Search } from '@element-plus/icons-vue'
import { matchesSearch } from '../../utils/search'

const props = defineProps({
  active: { type: Boolean, default: false },
  items: { type: Array, default: () => [] },
  roomName: { type: String, default: '' },
  productBusiness: { type: Boolean, default: false },
  hideFooter: { type: Boolean, default: false },
  sessionKey: { type: Number, default: 0 },
})

const emit = defineEmits(['confirm', 'selection-change'])
const keyword = shallowRef('')
const selectedRows = ref(new Map())

function rowKey(row) {
  if (row.product_id) return `product-${row.product_id}`
  if (row.snapshot_json?.temp_product_id) return `temp-${row.snapshot_json.temp_product_id}`
  return `snapshot-${row.snapshot_json?.name || row.id}`
}

const uniqueRows = computed(() => {
  const seen = new Set()
  return props.items.filter(row => {
    const key = rowKey(row)
    if (seen.has(key)) return false
    seen.add(key)
    return true
  })
})

const visibleRows = computed(() => {
  if (!keyword.value.trim()) return uniqueRows.value
  return uniqueRows.value.filter(row => {
    const snapshot = row.snapshot_json || {}
    return matchesSearch(keyword.value, [snapshot.name, snapshot.brand, snapshot.model, snapshot.category, snapshot.sku])
  })
})

const selectedList = computed(() => [...selectedRows.value.values()])

function isSelected(row) {
  return selectedRows.value.has(rowKey(row))
}

function toggleRow(row) {
  const key = rowKey(row)
  const next = new Map(selectedRows.value)
  if (next.has(key)) next.delete(key)
  else next.set(key, row)
  selectedRows.value = next
  emit('selection-change', selectedList.value)
}

function selectFirstVisibleRow() {
  const first = visibleRows.value[0]
  if (first && !isSelected(first)) toggleRow(first)
}

function itemImage(row) {
  const snapshot = row.snapshot_json || {}
  if (snapshot.image_url) return snapshot.image_url
  const first = Array.isArray(snapshot.images) ? snapshot.images[0] : null
  return typeof first === 'string' ? first : first?.url || ''
}

function formatPrice(value) {
  return Number(value || 0).toLocaleString('zh-CN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })
}

function confirmSelection() {
  if (selectedList.value.length) emit('confirm', selectedList.value)
}

watch(() => props.active, isActive => {
  if (!isActive) return
  keyword.value = ''
})

watch(() => props.sessionKey, () => {
  selectedRows.value = new Map()
  emit('selection-change', [])
})
</script>

<template>
  <div class="existing-picker">
    <div class="existing-toolbar">
      <div>
        <strong>从当前方案复用</strong>
        <span>{{ productBusiness ? `共 ${uniqueRows.length} 种商品，可再次加入产品清单` : `共 ${uniqueRows.length} 种商品，可复制到其他教室` }}</span>
      </div>
      <el-input v-model="keyword" clearable placeholder="搜索商品、品牌或型号" @keyup.enter="selectFirstVisibleRow">
        <template #prefix><el-icon><Search /></el-icon></template>
      </el-input>
    </div>

    <div v-if="visibleRows.length" class="existing-grid">
      <article
        v-for="row in visibleRows"
        :key="rowKey(row)"
        class="existing-card"
        :class="{ selected: isSelected(row) }"
        @click="toggleRow(row)"
      >
        <div class="existing-image">
          <el-image v-if="itemImage(row)" :src="itemImage(row)" fit="cover" />
          <div v-else class="existing-placeholder"><el-icon><PictureFilled /></el-icon></div>
        </div>
        <div class="existing-copy">
          <div class="existing-context">
            <span>{{ row.snapshot_json?.category || '未分类' }}</span>
            <em v-if="!productBusiness">来自 {{ row.classroom_type || '未分组' }}</em>
          </div>
          <h3>{{ row.snapshot_json?.name || row.product_name || '--' }}</h3>
          <p>{{ [row.snapshot_json?.brand, row.snapshot_json?.model].filter(Boolean).join(' / ') || '暂无品牌型号' }}</p>
          <div class="existing-footer">
            <div><small>参考单价</small><strong>¥{{ formatPrice(row.unit_price) }}</strong></div>
            <el-button :type="isSelected(row) ? 'success' : 'primary'" plain @click.stop="toggleRow(row)">
              <el-icon><Check v-if="isSelected(row)" /><Plus v-else /></el-icon>
              {{ isSelected(row) ? '已选择' : '选择' }}
            </el-button>
          </div>
        </div>
      </article>
    </div>

    <el-empty v-else description="当前方案还没有可复用的商品" :image-size="76" />

    <div v-if="!hideFooter" class="existing-confirm-bar">
      <span>已选择 <strong>{{ selectedList.length }}</strong> 项商品</span>
      <el-button type="primary" :disabled="!selectedList.length" @click="confirmSelection">
        {{ productBusiness ? '确认添加到产品清单' : `确认添加到${roomName || '当前教室'}` }}
      </el-button>
    </div>
  </div>
</template>

<style scoped>
.existing-picker { min-height: 100%; padding: 0 2px 24px; }
.existing-toolbar {
  position: sticky; top: 0; z-index: 3; display: flex; align-items: end; justify-content: space-between;
  gap: 18px; margin-bottom: 14px; padding: 12px 14px; border: 1px solid #e2e8f0;
  border-radius: 8px; background: rgba(248, 250, 252, 0.97); backdrop-filter: blur(8px);
}
.existing-toolbar > div { display: grid; gap: 3px; }
.existing-toolbar strong { color: #172033; font-size: 14px; }
.existing-toolbar span { color: #64748b; font-size: 12px; }
.existing-toolbar :deep(.el-input) { width: min(360px, 42vw); }
.existing-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.existing-card {
  display: grid; grid-template-columns: 124px minmax(0, 1fr); min-height: 158px; overflow: hidden;
  border: 1px solid #e2e8f0; border-radius: 8px; background: #fff; cursor: pointer;
  transition: border-color 180ms ease, box-shadow 180ms ease, transform 180ms ease;
}
.existing-card:hover { border-color: #93c5fd; transform: translateY(-2px); }
.existing-card.selected { border-color: #2563eb; background: #f8fbff; box-shadow: 0 0 0 2px rgba(37,99,235,.1); }
.existing-image { overflow: hidden; border-right: 1px solid #eef2f7; background: #f8fafc; }
.existing-image :deep(.el-image), .existing-placeholder { width: 100%; height: 100%; }
.existing-placeholder { display: grid; place-items: center; color: #94a3b8; font-size: 30px; }
.existing-copy { display: flex; min-width: 0; padding: 13px 14px; flex-direction: column; }
.existing-context { display: flex; align-items: center; justify-content: space-between; gap: 8px; color: #64748b; font-size: 11px; }
.existing-context span, .existing-context em { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.existing-context em { color: #1d4ed8; font-style: normal; }
.existing-copy h3 { margin: 8px 0 4px; overflow: hidden; color: #172033; font-size: 14px; text-overflow: ellipsis; white-space: nowrap; }
.existing-copy p { margin: 0; overflow: hidden; color: #64748b; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.existing-footer { display: flex; align-items: end; justify-content: space-between; gap: 10px; margin-top: auto; }
.existing-footer small, .existing-footer strong { display: block; }
.existing-footer small { color: #94a3b8; font-size: 10px; }
.existing-footer strong { margin-top: 2px; color: #dc2626; font-size: 15px; font-variant-numeric: tabular-nums; }
.existing-confirm-bar {
  position: sticky; bottom: 0; z-index: 4; display: flex; align-items: center; justify-content: space-between;
  gap: 16px; margin-top: 16px; padding: 12px 14px; border-top: 1px solid #dbe4f0;
  background: rgba(255,255,255,.97); box-shadow: 0 -8px 20px rgba(15,23,42,.06); backdrop-filter: blur(8px);
}
.existing-confirm-bar span { color: #475569; font-size: 13px; }
.existing-confirm-bar strong { color: #1d4ed8; font-size: 18px; }
@media (max-width: 980px) {
  .existing-toolbar { align-items: stretch; flex-direction: column; }
  .existing-toolbar :deep(.el-input) { width: 100%; }
  .existing-grid { grid-template-columns: 1fr; }
  .existing-card { grid-template-columns: 104px minmax(0, 1fr); }
}
</style>
