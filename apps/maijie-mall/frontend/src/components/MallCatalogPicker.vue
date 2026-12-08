<template>
  <div class="mall-catalog-picker">
    <div class="catalog-field">
      <span v-if="showLabels" class="catalog-label">一级分类</span>
      <el-select
        :model-value="parentId"
        :placeholder="parentPlaceholder"
        class="catalog-select"
        clearable
        filterable
        @change="handleParentChange"
        @clear="handleParentClear"
      >
        <el-option
          v-for="item in parentOptions"
          :key="item.id"
          :label="item.name"
          :value="item.id"
        />
      </el-select>
    </div>
    <div class="catalog-field">
      <span v-if="showLabels" class="catalog-label">二级分类</span>
      <el-select
        :model-value="secondId"
        :placeholder="secondPlaceholder"
        class="catalog-select"
        clearable
        filterable
        :disabled="!parentId"
        @change="handleSecondChange"
        @clear="handleSecondClear"
      >
        <el-option
          v-for="item in secondOptions"
          :key="item.id"
          :label="item.name"
          :value="item.id"
        />
      </el-select>
    </div>
    <div class="catalog-field catalog-field--third">
      <span v-if="showLabels" class="catalog-label">三级分类</span>
      <div class="third-select-row">
        <el-select
          :model-value="thirdId || (secondOptions.find(item => Number(item.id) === Number(secondId))?.children?.length ? null : secondId)"
          :placeholder="thirdPlaceholder"
          class="catalog-select"
          clearable
          filterable
          :disabled="!secondId"
          @change="handleThirdChange"
          @clear="handleThirdClear"
        >
          <el-option
            v-for="item in thirdOptions"
            :key="item.id"
            :label="item.name"
            :value="item.id"
          />
        </el-select>
        <el-button
          v-if="secondId"
          class="add-third-button"
          link
          type="primary"
          :title="'新增三级分类'"
          @click="emitAddThird"
        >
          <el-icon><Plus /></el-icon>
          新增三级分类
        </el-button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { Plus } from '@element-plus/icons-vue'

const props = defineProps({
  modelValue: {
    type: [Number, String, null],
    default: null,
  },
  catalogs: {
    type: Array,
    default: () => [],
  },
  parentPlaceholder: {
    type: String,
    default: '先选择一级类目',
  },
  secondPlaceholder: {
    type: String,
    default: '选择二级分类',
  },
  thirdPlaceholder: {
    type: String,
    default: '选择三级分类',
  },
  showLabels: {
    type: Boolean,
    default: false,
  },
  includeTemp: {
    type: Boolean,
    default: false,
  },
  includePartner: {
    type: Boolean,
    default: true,
  },
  includeOwn: {
    type: Boolean,
    default: true,
  },
})

const emit = defineEmits(['update:modelValue', 'change', 'parent-change', 'add-third'])

const parentId = ref(null)
const secondId = ref(null)
const thirdId = ref(null)

const parentOptions = computed(() => {
  return (props.catalogs || []).filter((item) => {
    if (!props.includeTemp && item.product_scope === 'temp') return false
    if (!props.includePartner && item.product_scope === 'partner') return false
    if (!props.includeOwn && item.product_scope === 'own') return false
    return item.status !== 'inactive'
  })
})

const secondOptions = computed(() => {
  const parent = parentOptions.value.find(item => Number(item.id) === Number(parentId.value))
  return (parent?.children || []).filter(item => item.status !== 'inactive')
})

const thirdOptions = computed(() => {
  const second = secondOptions.value.find(item => Number(item.id) === Number(secondId.value))
  return (second?.children || []).filter(item => item.status !== 'inactive')
})

function findPath(list, id, path = []) {
  if (!id) return null
  for (const item of list || []) {
    const nextPath = [...path, item]
    if (Number(item.id) === Number(id)) return nextPath
    const found = findPath(item.children || [], id, nextPath)
    if (found) return found
  }
  return null
}

function selectedOption(value) {
  const path = findPath(parentOptions.value, value) || []
  const parent = path[0] || null
  const second = path[1] || null
  const child = path[2] || (path.length === 2 ? path[1] : null)
  return { parent, second, child, level: path.length }
}

function emitValue(value, option = null) {
  const normalized = value || null
  const selected = option || selectedOption(normalized)
  emit('update:modelValue', normalized)
  emit('change', normalized, selected)
}

function findPathForValue(value) {
  return findPath(parentOptions.value, value) || []
}

function emitAddThird() {
  const second = secondOptions.value.find(item => Number(item.id) === Number(secondId.value)) || null
  if (second) emit('add-third', second)
}

function handleParentChange(value) {
  parentId.value = value || null
  secondId.value = null
  thirdId.value = null
  const parent = parentOptions.value.find(item => Number(item.id) === Number(parentId.value)) || null
  emit('parent-change', parentId.value, { parent, second: null, child: null, level: parent ? 1 : 0 })
  emitValue(null, { parent, second: null, child: null, level: parent ? 1 : 0 })
}

function handleParentClear() {
  handleParentChange(null)
}

function handleSecondChange(value) {
  secondId.value = value || null
  thirdId.value = null
  const parent = parentOptions.value.find(item => Number(item.id) === Number(parentId.value)) || null
  const second = secondOptions.value.find(item => Number(item.id) === Number(secondId.value)) || null
  emit('parent-change', parentId.value, { parent, second, child: null, level: second ? 2 : parent ? 1 : 0 })
  // Keep a second-level selection valid for existing categories that have no third-level children yet.
  emitValue(second?.id || null, { parent, second, child: second, level: second ? 2 : parent ? 1 : 0 })
}

function handleSecondClear() {
  secondId.value = null
  thirdId.value = null
  const parent = parentOptions.value.find(item => Number(item.id) === Number(parentId.value)) || null
  emit('parent-change', parentId.value, { parent, second: null, child: null, level: parent ? 1 : 0 })
  emitValue(null, { parent, second: null, child: null, level: parent ? 1 : 0 })
}

function handleThirdChange(value) {
  thirdId.value = value || null
  const parent = parentOptions.value.find(item => Number(item.id) === Number(parentId.value)) || null
  const second = secondOptions.value.find(item => Number(item.id) === Number(secondId.value)) || null
  const child = thirdOptions.value.find(item => Number(item.id) === Number(thirdId.value)) || null
  emitValue(child?.id || second?.id || null, { parent, second, child: child || second, level: child ? 3 : second ? 2 : parent ? 1 : 0 })
}

function handleThirdClear() {
  thirdId.value = null
  handleThirdChange(null)
}

/*
 * Keep the component compatible with records saved before the third selector
 * existed. A saved second-level id is still shown and remains selectable.
 */
function syncSelectionFromModel() {
  const path = findPathForValue(props.modelValue)
  parentId.value = path[0]?.id || null
  secondId.value = path[1]?.id || null
  thirdId.value = path.length >= 3 ? path[2]?.id || null : null
}

watch(
  () => [props.modelValue, props.catalogs],
  syncSelectionFromModel,
  { immediate: true, deep: true },
)
</script>

<style scoped>
.mall-catalog-picker {
  width: 100%;
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.catalog-field { min-width: 0; }
.catalog-label { display: block; margin: 0 0 6px; color: #475569; font-size: 12px; font-weight: 600; }
.third-select-row { display: flex; min-width: 0; align-items: center; gap: 6px; }
.third-select-row .catalog-select { min-width: 0; flex: 1; }
.add-third-button { flex: 0 0 auto; padding: 0 2px; }

.catalog-select {
  width: 100%;
}

@media (max-width: 640px) {
  .mall-catalog-picker {
    grid-template-columns: 1fr;
  }
}
</style>
