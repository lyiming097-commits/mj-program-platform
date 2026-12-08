<template>
  <div class="product-category-picker">
    <div class="category-field">
      <span v-if="showLabels" class="category-label">一级分类</span>
      <el-select
        :model-value="rootId"
        placeholder="选择一级分类"
        class="category-select"
        clearable
        filterable
        @change="handleRootChange"
        @clear="handleRootClear"
      >
        <el-option v-for="item in rootOptions" :key="item.id" :label="item.name" :value="item.id" />
      </el-select>
    </div>

    <div class="category-field">
      <span v-if="showLabels" class="category-label">二级分类</span>
      <el-select
          :model-value="secondId"
          placeholder="选择二级分类"
          class="category-select"
          clearable
          filterable
          :disabled="!rootId"
          @change="handleSecondChange"
          @clear="handleSecondClear"
        >
          <el-option v-for="item in secondOptions" :key="item.id" :label="item.name" :value="item.id" />
        </el-select>
    </div>

    <div class="category-field">
      <span v-if="showLabels" class="category-label">三级分类</span>
      <el-select
          :model-value="thirdId"
          placeholder="选择三级分类"
          class="category-select"
          clearable
          filterable
          :disabled="!secondId"
          @change="handleThirdChange"
          @clear="handleThirdClear"
        >
          <el-option v-for="item in thirdOptions" :key="item.id" :label="item.name" :value="item.id" />
          <template #footer>
            <el-button text type="primary" class="select-add-category" @click="emit('add-third', selectedSecond)">
              <el-icon><Plus /></el-icon>
              新增三级分类
            </el-button>
            <el-button v-if="desktopCategories && selectedThird && fourthReady && !fourthOptions.length" text type="primary" class="select-add-category" @click="emit('add-fourth', selectedThird)">
              <el-icon><Plus /></el-icon>在所选系列下新增分类
            </el-button>
          </template>
        </el-select>
    </div>
    <div v-if="desktopCategories && fourthOptions.length" class="category-field">
      <span v-if="showLabels" class="category-label">子分类</span>
      <el-select :model-value="fourthId" aria-label="子分类" placeholder="不细分" class="category-select"
        clearable filterable :disabled="!thirdId || !fourthReady" @change="handleFourthChange">
        <el-option v-for="item in fourthOptions" :key="item.id" :label="item.name" :value="item.id" />
        <template #footer>
          <el-button text type="primary" class="select-add-category" @click="emit('add-fourth', selectedThird)">
            <el-icon><Plus /></el-icon>新增子分类
          </el-button>
        </template>
      </el-select>
    </div>
  </div>
</template>

<script setup>
import { isNamedCategory, useDesktopCategoryControls } from '../utils/categoryDesktop'
import { computed, ref, watch } from 'vue'
import { Plus } from '@element-plus/icons-vue'

const desktopCategories = useDesktopCategoryControls()

const props = defineProps({
  modelValue: { type: [Number, String, null], default: null },
  categories: { type: Array, default: () => [] },
  showLabels: { type: Boolean, default: false },
})

const emit = defineEmits(['update:modelValue', 'change', 'add-third', 'add-fourth'])
const rootId = ref(null)
const secondId = ref(null)
const thirdId = ref(null)
const fourthId = ref(null)

const rootOptions = computed(() => (props.categories || []).filter(item => (
  item.status !== 'inactive' && (desktopCategories.value ? isNamedCategory(item.name) : String(item.name || '').trim() !== '未分类')
)))
const selectedRoot = computed(() => rootOptions.value.find(item => Number(item.id) === Number(rootId.value)) || null)
const secondOptions = computed(() => (selectedRoot.value?.children || []).filter(item => item.status !== 'inactive'))
const selectedSecond = computed(() => secondOptions.value.find(item => Number(item.id) === Number(secondId.value)) || null)
const thirdOptions = computed(() => (selectedSecond.value?.children || []).filter(item => item.status !== 'inactive'))

const selectedThird = computed(() => thirdOptions.value.find(item => item.id === thirdId.value))
const fourthOptions = computed(() => (selectedThird.value?.children || []).filter(item => item.status !== 'inactive' && isNamedCategory(item.name)))

const fourthReady = computed(() => selectedRoot.value?.category_max_depth >= 4 || fourthOptions.value.length > 0)

function handleFourthChange(value) {
  fourthId.value = value || null
  emitSelection(fourthId.value || thirdId.value)
}

function findPath(nodes, id, path = []) {
  if (!id) return []
  for (const node of nodes || []) {
    const nextPath = [...path, node]
    if (Number(node.id) === Number(id)) return nextPath
    const found = findPath(node.children || [], id, nextPath)
    if (found.length) return found
  }
  return []
}

function emitSelection(value, option = null) {
  const normalized = value || null
  emit('update:modelValue', normalized)
  const path = findPath(rootOptions.value, normalized)
  emit('change', normalized, option || {
    root: path[0] || null,
    second: path[1] || null,
    third: path[2] || (path.length === 2 ? path[1] : null),
    fourth: path[3] || null,
    level: path.length,
  })
}

function handleRootChange(value) {
  rootId.value = value || null
  secondId.value = null
  fourthId.value = null
  thirdId.value = null
  const root = selectedRoot.value
  emitSelection(null, { root, second: null, third: null, level: root ? 1 : 0 })
}

function handleRootClear() {
  handleRootChange(null)
}

function handleSecondChange(value) {
  secondId.value = value || null
  fourthId.value = null
  thirdId.value = null
  const root = selectedRoot.value
  const second = selectedSecond.value
  // Existing second-level-only records remain valid until a third-level child is chosen.
  emitSelection(second?.id || null, { root, second, third: second, level: second ? 2 : root ? 1 : 0 })
}

function handleSecondClear() {
  secondId.value = null
  fourthId.value = null
  thirdId.value = null
  emitSelection(null, { root: selectedRoot.value, second: null, third: null, level: rootId.value ? 1 : 0 })
}

function handleThirdChange(value) {
  fourthId.value = null
  thirdId.value = value || null
  const root = selectedRoot.value
  const second = selectedSecond.value
  const third = thirdOptions.value.find(item => Number(item.id) === Number(thirdId.value)) || null
  emitSelection(third?.id || second?.id || null, { root, second, third: third || second, level: third ? 3 : second ? 2 : root ? 1 : 0 })
}

function handleThirdClear() {
  fourthId.value = null
  thirdId.value = null
  handleThirdChange(null)
}

function syncSelection() {
  const path = findPath(rootOptions.value, props.modelValue)
  rootId.value = path[0]?.id || null
  secondId.value = path[1]?.id || null
  fourthId.value = isNamedCategory(path[3]?.name) ? path[3].id : null
  thirdId.value = path.length >= 3 ? path[2]?.id || null : null
}

watch(() => [props.modelValue, props.categories], syncSelection, { immediate: true, deep: true })
</script>

<style scoped>
.product-category-picker {
  width: 100%;
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.category-field { min-width: 0; }
.category-label { display: block; margin-bottom: 6px; color: #475569; font-size: 12px; font-weight: 600; }
.category-select { width: 100%; }
.select-add-category { width: 100%; justify-content: flex-start; }

@media (max-width: 760px) {
  .product-category-picker { grid-template-columns: 1fr; }
}
@media (min-width: 768px) { .product-category-picker:has(> :nth-child(4)) { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
</style>
