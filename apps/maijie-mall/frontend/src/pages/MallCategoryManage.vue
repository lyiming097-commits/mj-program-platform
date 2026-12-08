<script setup>
import { isNamedCategory, useDesktopCategoryControls } from '../utils/categoryDesktop'
import { computed, onBeforeUnmount, onMounted, reactive, shallowRef, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../api'

const desktopCategories = useDesktopCategoryControls()

const archiveTree = shallowRef([])
const treeData = computed(() => desktopCategories.value ? visibleSettingsTree(archiveTree.value) : archiveTree.value)
const loading = shallowRef(false)
const refreshing = shallowRef(false)
const savingIds = shallowRef([])
const selectedRootId = shallowRef(null)
const selectedSecondId = shallowRef(null)
const selectedThirdId = shallowRef(null)
const dragging = shallowRef(null)
const drafts = reactive({ third: '', fourth: '' })
let loadSequence = 0
let disposed = false

const allCategories = computed(() => flattenTree(treeData.value))
const sourceCount = computed(() => allCategories.value.filter(item => item.is_source).length)
const localCount = computed(() => allCategories.value.length - sourceCount.value)
const activeCount = computed(() => allCategories.value.filter(item => item.status === 'active').length)
const selectedRoot = computed(() => treeData.value.find(item => item.id === selectedRootId.value) || null)
const selectedSecond = computed(() => selectedRoot.value?.children?.find(item => item.id === selectedSecondId.value) || null)

const selectedThird = computed(() => selectedSecond.value?.children?.find(item => item.id === selectedThirdId.value) || selectedSecond.value?.children?.[0] || null)

const fourthReady = computed(() => selectedRoot.value?.category_max_depth >= 4 || Boolean(selectedThird.value?.children?.length))
const addingUnderId = shallowRef(null)
watch(() => selectedThird.value?.id, () => { addingUnderId.value = null; drafts.fourth = '' })
const showSubcategories = computed(() => desktopCategories.value && selectedThird.value && (selectedThird.value.children?.length || addingUnderId.value === selectedThird.value.id))
const leafColumns = computed(() => [
  { key: 'third', label: '三级分类', parent: selectedSecond.value },
  ...(showSubcategories.value ? [{ key: 'fourth', label: '子分类', parent: selectedThird.value }] : []),
])

function flattenTree(nodes) {
  return nodes.flatMap(node => [node, ...flattenTree(node.children || [])])
}

function visibleSettingsTree(nodes) {
  // Keep disabled nodes in settings so their switch can be turned back on.
  // Legacy source trees are already excluded by the API serializer.
  return (Array.isArray(nodes) ? nodes : [])
    .filter(item => isNamedCategory(item.name))
    .map(item => ({ ...item, children: visibleSettingsTree(item.children) }))
}

function selectRoot(id) {
  selectedRootId.value = id
  const root = treeData.value.find(item => item.id === id)
  selectedSecondId.value = root?.children?.[0]?.id || null
}

function selectSecond(id) {
  selectedSecondId.value = id
}

function reconcileSelection() {
  const root = treeData.value.find(item => item.id === selectedRootId.value) || treeData.value[0]
  selectedRootId.value = root?.id || null
  const second = root?.children?.find(item => item.id === selectedSecondId.value) || root?.children?.[0]
  selectedSecondId.value = second?.id || null
}

async function loadCategories() {
  const sequence = ++loadSequence
  loading.value = true
  try {
    const res = await api.get('/categories', { params: { include_inactive: true, local_only: true } })
    if (disposed || sequence !== loadSequence) return
    archiveTree.value = Array.isArray(res.data) ? res.data : []
    reconcileSelection()
  } finally {
    if (sequence === loadSequence) loading.value = false
  }
}

async function refreshCategories() {
  if (refreshing.value || disposed) return
  refreshing.value = true
  try {
    // Keep the current tree usable while the archive is synchronized. Read
    // local data again afterwards so edits made during sync are not replaced
    // by the older refresh response.
    await api.get('/categories', { params: { include_inactive: true, refresh: true } })
    if (!disposed) await loadCategories()
  } catch {
    // The common API handler displays the error; keep the last usable tree.
  } finally {
    refreshing.value = false
  }
}

async function updateDisplay(row, patch, message = '商城展示配置已更新') {
  if (!row?.id || savingIds.value.includes(row.id)) return
  savingIds.value = [...savingIds.value, row.id]
  try {
    await api.put(`/categories/${row.id}`, patch)
    ElMessage.success(message)
    await loadCategories()
  } finally {
    savingIds.value = savingIds.value.filter(id => id !== row.id)
  }
}

async function addCategory(level) {
  const parent = level === 'fourth' ? selectedThird.value : selectedSecond.value
  const name = drafts[level].trim()
  if (!parent || !name || (level === 'fourth' && !fourthReady.value)) return
  try {
    await api.post('/categories', { name, parent_id: parent.id })
    drafts[level] = ''
    ElMessage.success('商城分类已新增，可拖至所需位置')
    await loadCategories()
  } catch (error) {
    // The common response handler already presents API errors. Keep the input
    // so a user can adjust a duplicate name without retyping it.
  }
}

async function removeCategory(row) {
  if (!row?.id || row.is_source || savingIds.value.includes(row.id)) return
  try {
    await ElMessageBox.confirm(
      `确定删除商城新增分类“${row.name}”吗？删除后不可恢复。`,
      '删除分类',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
    savingIds.value = [...savingIds.value, row.id]
    await api.delete(`/categories/${row.id}`)
    ElMessage.success('商城新增分类已删除')
    await loadCategories()
  } catch (error) {
    if (error === 'cancel' || error === 'close') return
  } finally {
    savingIds.value = savingIds.value.filter(id => id !== row?.id)
  }
}

function isSaving(row) {
  return savingIds.value.includes(row.id)
}

function startDrag(level, parentId, row, event) {
  if (level !== 'root' && row?.is_source) {
    event.preventDefault()
    return
  }
  dragging.value = { level, parentId: parentId || null, row }
  event.dataTransfer.effectAllowed = 'move'
  event.dataTransfer.setData('text/plain', String(row.id))
}

function finishDrag() {
  dragging.value = null
}

async function dropBeforeOrAfter(level, parentId, target, event) {
  const source = dragging.value
  if (!source || source.level !== level || source.parentId !== (parentId || null) || source.row.id === target.id) return
  event.preventDefault()
  const rect = event.currentTarget.getBoundingClientRect()
  const placeAfter = event.clientY > rect.top + rect.height / 2
  const patch = placeAfter ? { after_id: target.id } : { before_id: target.id }
  const moved = source.row
  finishDrag()
  await updateDisplay(moved, patch, '分类展示顺序已调整')
}

function allowDrop(level, parentId, target, event) {
  const source = dragging.value
  if (!source || source.level !== level || source.parentId !== (parentId || null) || source.row.id === target.id) return
  event.preventDefault()
  event.dataTransfer.dropEffect = 'move'
}

watch(treeData, reconcileSelection)
onMounted(async () => {
  try {
    await loadCategories()
  } catch {
    // A successful archive refresh can still recover an initial load failure.
  }
  if (!disposed) refreshCategories()
})
onBeforeUnmount(() => {
  disposed = true
  loadSequence += 1
})
</script>

<template>
  <div class="mall-category-manage">
    <header class="page-head">
      <div class="head-copy">
        <span class="eyebrow">商城设置</span>
        <h1>商城类目</h1>
      </div>
      <div class="head-actions">
        <span class="summary">{{ sourceCount }} 个档案分类 · {{ localCount }} 个商城新增 · {{ activeCount }} 个展示中</span>
      <el-button :loading="loading || refreshing" :aria-busy="loading || refreshing" @click="refreshCategories"><el-icon><Refresh /></el-icon>刷新产品分类</el-button>
      </div>
    </header>

    <section v-loading="loading && !treeData.length" class="category-manager" :aria-busy="loading && !treeData.length">
      <aside class="category-column category-column--domain">
        <header class="column-head">
          <div><strong>产品域</strong><span>一级分类</span></div>
          <em>{{ treeData.length }} 类</em>
        </header>
        <div class="category-list">
          <button
            v-for="item in treeData"
            :key="item.id"
            type="button"
            class="category-card"
            :class="{ selected: selectedRootId === item.id, inactive: item.status !== 'active', draggable: true }"
            draggable="true"
            @click="selectRoot(item.id)"
            @dragstart="startDrag('root', null, item, $event)"
            @dragend="finishDrag"
            @dragover="allowDrop('root', null, item, $event)"
            @drop="dropBeforeOrAfter('root', null, item, $event)"
          >
            <span class="drag-handle" title="拖拽排序">⠿</span>
            <span class="card-copy">
              <span class="card-title">{{ item.name }}</span>
              <span class="card-meta">{{ item.children?.length || 0 }} 个二级分类</span>
            </span>
            <span class="card-side">
              <span class="source-tag" :class="{ local: !item.is_source }">{{ item.is_source ? '档案同步' : '商城新增' }}</span>
              <el-switch
                :model-value="item.status === 'active'"
                :loading="isSaving(item)"
                size="small"
                @click.stop
                @change="value => updateDisplay(item, { status: value ? 'active' : 'inactive' })"
              />
            </span>
          </button>
          <div v-if="!treeData.length && !loading" class="empty-state">暂无产品域</div>
        </div>
      </aside>

      <aside class="category-column">
        <header class="column-head">
          <div><strong>二级分类</strong><span>{{ selectedRoot?.name || '请先选择产品域' }}</span></div>
          <em>{{ selectedRoot?.children?.length || 0 }} 类</em>
        </header>
        <div v-if="selectedRoot" class="category-list">
          <button
            v-for="item in selectedRoot.children"
            :key="item.id"
            type="button"
            class="category-card"
            :class="{ selected: selectedSecondId === item.id, inactive: item.status !== 'active', draggable: !item.is_source }"
            :draggable="!item.is_source"
            @click="selectSecond(item.id)"
            @dragstart="startDrag('second', selectedRoot.id, item, $event)"
            @dragend="finishDrag"
            @dragover="allowDrop('second', selectedRoot.id, item, $event)"
            @drop="dropBeforeOrAfter('second', selectedRoot.id, item, $event)"
          >
            <span v-if="!item.is_source" class="drag-handle" title="拖拽排序">⠿</span>
            <span class="card-copy">
              <span class="card-title">{{ item.name }}</span>
              <span class="card-meta">{{ item.children?.length || 0 }} 个三级分类</span>
            </span>
            <span class="card-side">
              <span class="source-tag" :class="{ local: !item.is_source }">{{ item.is_source ? '档案同步' : '商城新增' }}</span>
              <span v-if="!item.is_source" class="delete-action" title="删除商城新增分类" @click.stop="removeCategory(item)"><el-icon><Delete /></el-icon></span>
              <el-switch
                :model-value="item.status === 'active'"
                :loading="isSaving(item)"
                size="small"
                @click.stop
                @change="value => updateDisplay(item, { status: value ? 'active' : 'inactive' })"
              />
            </span>
          </button>
          <div v-if="!selectedRoot.children?.length" class="empty-state">暂无二级分类</div>
        </div>
        <div v-else class="empty-state">请先选择产品域</div>
      </aside>

      <section v-for="column in leafColumns" :key="column.key" class="category-column category-column--third">
        <header class="column-head">
          <div><strong>{{ column.label }}</strong><span>{{ column.parent?.name || '请选择上级分类' }}</span></div>
          <em>{{ column.parent?.children?.length || 0 }} 类</em>
        </header>
        <div v-if="column.parent" class="category-list">
          <button
            v-for="item in column.parent.children"
            :key="item.id"
            type="button"
            class="category-card category-card--third"
            :class="{ inactive: item.status !== 'active', draggable: !item.is_source, selected: desktopCategories && column.key === 'third' && selectedThird?.id === item.id }"
            :draggable="!item.is_source"
            @click="column.key === 'third' && (selectedThirdId = item.id)"
            @dragstart="startDrag(column.key, column.parent.id, item, $event)"
            @dragend="finishDrag"
            @dragover="allowDrop(column.key, column.parent.id, item, $event)"
            @drop="dropBeforeOrAfter(column.key, column.parent.id, item, $event)"
          >
            <span v-if="!item.is_source" class="drag-handle" title="拖拽排序">⠿</span>
            <span class="card-copy">
              <span class="card-title">{{ item.name }}</span>
              <span v-if="item.description" class="card-meta">{{ item.description }}</span>
              <span v-else class="card-meta">{{ column.key === 'third' && desktopCategories && item.children?.length ? item.children.length + ' 个子分类' : '商品筛选末级分类' }}</span>
              <span class="card-count">{{ Number(item.product_count) || 0 }} 个商品</span>
            </span>
            <span class="card-side">
              <span class="source-tag" :class="{ local: !item.is_source }">{{ item.is_source ? '档案同步' : '商城新增' }}</span>
              <span v-if="!item.is_source" class="delete-action" title="删除商城新增分类" @click.stop="removeCategory(item)"><el-icon><Delete /></el-icon></span>
              <el-switch
                :model-value="item.status === 'active'"
                :loading="isSaving(item)"
                size="small"
                @click.stop
                @change="value => updateDisplay(item, { status: value ? 'active' : 'inactive' })"
              />
            </span>
          </button>
          <div v-if="!column.parent.children?.length" class="empty-state">{{ '暂无' + column.label }}</div>
        </div>
        <div v-else class="empty-state">请选择上级分类</div>
        <footer class="column-foot">
          <form @submit.prevent="addCategory(column.key)">
            <el-input v-model.trim="drafts[column.key]" :disabled="!column.parent || (column.key === 'fourth' && !fourthReady)" :placeholder="'新增商城' + column.label" maxlength="100" />
            <el-button native-type="submit" type="primary" :disabled="!column.parent || (column.key === 'fourth' && !fourthReady) || !drafts[column.key].trim()">新增</el-button>
          </form>
          <el-button v-if="column.key === 'third' && desktopCategories && selectedThird && fourthReady && !showSubcategories" link type="primary" @click="addingUnderId = selectedThird.id">在所选系列下新增分类</el-button>
        </footer>
      </section>
    </section>
  </div>
</template>

<style scoped>
.mall-category-manage {
  min-height: 100%;
  color: #1e293b;
  --blue: #2563eb;
  --line: #e2e8f0;
  --muted: #94a3b8;
}

.page-head {
  display: flex;
  min-height: 82px;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  margin-bottom: 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: #fff;
  padding: 14px 18px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, .05);
}
.head-copy { min-width: 0; }
.eyebrow { display: block; margin-bottom: 3px; color: var(--blue); font-size: 12px; font-weight: 700; }
.head-copy h1 { margin: 0; color: #0f172a; font-size: 20px; line-height: 28px; }
.head-copy p { margin: 4px 0 0; color: #64748b; font-size: 13px; }
.head-actions { display: flex; flex: 0 0 auto; align-items: center; gap: 14px; }
.summary { color: #64748b; font-size: 12px; white-space: nowrap; }

.category-manager {
  display: flex;
  min-height: 560px;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, .05);
}
.category-column { display: flex; width: 28%; min-width: 260px; flex-direction: column; border-left: 1px solid #f1f5f9; }
.category-column:first-child { border-left: 0; }
.category-column--domain { width: 25%; }
.category-column--third { width: 47%; min-width: 320px; }
.column-head { display: flex; min-height: 62px; align-items: center; justify-content: space-between; gap: 12px; border-bottom: 1px solid #f1f5f9; padding: 10px 14px; }
.column-head div { min-width: 0; }
.column-head strong, .column-head span { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.column-head strong { color: #0f172a; font-size: 14px; }
.column-head span { margin-top: 3px; color: #94a3b8; font-size: 11px; }
.column-head em { flex: 0 0 auto; color: #94a3b8; font-size: 12px; font-style: normal; }
.category-list { min-height: 0; flex: 1; overflow: auto; padding: 8px; background: #fff; }
.category-card { display: flex; width: 100%; min-height: 62px; align-items: flex-start; gap: 8px; margin-bottom: 8px; border: 1px solid #f1f5f9; border-radius: 6px; background: #fff; padding: 9px 10px; color: #334155; text-align: left; transition: border-color .16s ease, background-color .16s ease, box-shadow .16s ease; }
.category-card:hover { border-color: #cbd5e1; background: #f8fafc; }
.category-card.selected { border-color: #bfdbfe; background: #eff6ff; box-shadow: 0 1px 2px rgba(37, 99, 235, .08); }
.category-card.inactive { opacity: .62; }
.category-card.draggable { cursor: grab; }
.category-card.draggable:active { cursor: grabbing; }
.category-card--third { min-height: 64px; }
.drag-handle { width: 11px; flex: 0 0 auto; padding-top: 2px; color: #94a3b8; font-size: 19px; line-height: 18px; letter-spacing: -3px; cursor: grab; }
.card-copy { min-width: 0; flex: 1; }
.card-title, .card-meta { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.card-title { color: inherit; font-size: 14px; font-weight: 700; line-height: 20px; }
.card-meta { margin-top: 5px; color: #94a3b8; font-size: 11px; line-height: 16px; }
.card-count { display: block; margin-top: 2px; color: #64748b; font-size: 11px; line-height: 16px; }
.card-side { display: flex; flex: 0 0 auto; flex-direction: column; align-items: flex-end; gap: 8px; }
.source-tag { border-radius: 3px; background: #f1f5f9; padding: 2px 5px; color: #64748b; font-size: 10px; line-height: 14px; white-space: nowrap; }
.source-tag.local { background: #dbeafe; color: #1d4ed8; }
.delete-action { display: inline-flex; width: 22px; height: 22px; align-items: center; justify-content: center; border-radius: 4px; color: #94a3b8; cursor: pointer; transition: color .16s ease, background-color .16s ease; }
.delete-action:hover { background: #fef2f2; color: #dc2626; }
.empty-state { display: flex; min-height: 156px; align-items: center; justify-content: center; color: #94a3b8; font-size: 13px; text-align: center; }
.column-foot { border-top: 1px solid #f1f5f9; padding: 10px; background: #fff; }
.column-foot form { display: flex; align-items: center; gap: 8px; }
.column-foot :deep(.el-input) { min-width: 0; flex: 1; }
.column-foot :deep(.el-button) { margin: 0; }
.column-foot p { margin: 8px 2px 0; color: #94a3b8; font-size: 11px; line-height: 16px; }

@media (max-width: 1000px) {
  .category-manager { min-width: 860px; }
  .mall-category-manage { overflow-x: auto; }
}
@media (max-width: 720px) {
  .page-head { align-items: stretch; flex-direction: column; }
  .head-actions { align-items: stretch; flex-direction: column; }
  .summary { white-space: normal; }
}
@media (min-width: 768px) {
  .category-manager { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); grid-template-columns: none; min-width: 0; }
  .category-manager > .category-column { width: auto; min-width: 0; }
  .column-foot form { flex-wrap: wrap; }
  .column-foot :deep(.el-input) { min-width: min(100%, 110px); }
}
</style>
