<script setup>
import { reactive, watch } from 'vue'

const props = defineProps({
  rows: { type: Array, default: () => [] },
  loading: Boolean,
  savingIds: { type: Array, default: () => [] },
})

const emit = defineEmits(['configure'])
const expandedIds = reactive(new Set())

function isExpanded(row) {
  return expandedIds.has(String(row.id))
}

function isSaving(row) {
  return props.savingIds.includes(row.id)
}

function toggleLevel(row) {
  if (!row.children?.length) return
  const id = String(row.id)
  if (expandedIds.has(id)) expandedIds.delete(id)
  else expandedIds.add(id)
}

watch(
  () => props.rows,
  (rows) => {
    expandedIds.clear()
    function expand(nodes) {
      for (const row of nodes || []) {
        if (row.children?.length) {
          expandedIds.add(String(row.id))
          expand(row.children)
        }
      }
    }
    expand(rows)
  },
  { immediate: true },
)
</script>

<template>
  <div class="category-table-wrap">
    <div v-loading="loading" class="category-table" role="table" aria-label="产品分类商城展示配置">
      <div class="category-row category-header" role="row">
        <div role="columnheader">分类名称</div>
        <div role="columnheader">数据来源</div>
        <div role="columnheader">展示顺序</div>
        <div role="columnheader">商城展示</div>
      </div>

      <div v-if="!rows.length && !loading" class="empty-state">产品模块暂无分类</div>

      <section v-for="parent in rows" :key="parent.id" class="category-group">
        <div class="category-row parent-row" role="row">
          <div class="name-column" role="cell">
            <button
              type="button"
              class="name-cell level-1"
              :class="{ 'is-collapsible': parent.children?.length }"
              :aria-expanded="parent.children?.length ? isExpanded(parent) : undefined"
              @click="toggleLevel(parent)"
            >
              <span class="drawer-arrow" :class="{ expanded: isExpanded(parent) }"><el-icon><ArrowRight /></el-icon></span>
              <span class="category-mark"><el-icon><FolderOpened /></el-icon></span>
              <span class="name-copy">
                <strong>{{ parent.name }}</strong>
                <span>{{ parent.description || '产品模块一级分类' }}</span>
              </span>
              <span class="level-label level-label--first">一级</span>
            </button>
          </div>
          <div class="source-text" role="cell">产品模块</div>
          <div role="cell">
            <el-input-number
              class="sort-input"
              :model-value="parent.sort_order"
              :min="0"
              :max="9999"
              controls-position="right"
              :disabled="isSaving(parent)"
              @change="value => emit('configure', parent, { sort_order: value })"
            />
          </div>
          <div role="cell">
            <el-switch
              :model-value="parent.status === 'active'"
              :loading="isSaving(parent)"
              inline-prompt
              active-text="显示"
              inactive-text="隐藏"
              @change="value => emit('configure', parent, { status: value ? 'active' : 'inactive' })"
            />
          </div>
        </div>

        <div class="child-drawer" :class="{ expanded: isExpanded(parent) }" :aria-hidden="!isExpanded(parent)">
          <div class="child-drawer-inner">
            <div v-for="child in parent.children" :key="child.id" class="child-section">
              <div class="category-row child-row" role="row">
                <div class="name-column" role="cell">
                  <button
                    type="button"
                    class="name-cell level-2"
                    :class="{ 'is-collapsible': child.children?.length }"
                    :aria-expanded="child.children?.length ? isExpanded(child) : undefined"
                    @click="toggleLevel(child)"
                  >
                    <span class="child-indent"></span>
                    <span class="drawer-arrow" :class="{ expanded: isExpanded(child) }"><el-icon><ArrowRight /></el-icon></span>
                    <span class="category-mark"><el-icon><PriceTag /></el-icon></span>
                    <span class="name-copy">
                      <strong>{{ child.name }}</strong>
                      <span>{{ child.description || '产品模块二级分类' }}</span>
                    </span>
                    <span class="level-label level-label--second">二级</span>
                  </button>
                </div>
                <div class="source-text" role="cell">产品模块</div>
                <div role="cell">
                  <el-input-number
                    class="sort-input"
                    :model-value="child.sort_order"
                    :min="0"
                    :max="9999"
                    controls-position="right"
                    :disabled="isSaving(child)"
                    @change="value => emit('configure', child, { sort_order: value })"
                  />
                </div>
                <div role="cell">
                  <el-switch
                    :model-value="child.status === 'active'"
                    :loading="isSaving(child)"
                    inline-prompt
                    active-text="显示"
                    inactive-text="隐藏"
                    @change="value => emit('configure', child, { status: value ? 'active' : 'inactive' })"
                  />
                </div>
              </div>

              <div class="child-drawer" :class="{ expanded: isExpanded(child) }" :aria-hidden="!isExpanded(child)">
                <div class="child-drawer-inner">
                  <div v-for="third in child.children" :key="third.id" class="category-row grandchild-row" role="row">
                    <div class="name-column" role="cell">
                      <div class="name-cell level-3">
                        <span class="grandchild-indent"></span>
                        <span class="category-mark"><el-icon><CollectionTag /></el-icon></span>
                        <span class="name-copy">
                          <strong>{{ third.name }}</strong>
                          <span>{{ third.description || '产品模块三级分类' }}</span>
                        </span>
                        <span class="level-label level-label--third">三级</span>
                      </div>
                    </div>
                    <div class="source-text" role="cell">产品模块</div>
                    <div role="cell">
                      <el-input-number
                        class="sort-input"
                        :model-value="third.sort_order"
                        :min="0"
                        :max="9999"
                        controls-position="right"
                        :disabled="isSaving(third)"
                        @change="value => emit('configure', third, { sort_order: value })"
                      />
                    </div>
                    <div role="cell">
                      <el-switch
                        :model-value="third.status === 'active'"
                        :loading="isSaving(third)"
                        inline-prompt
                        active-text="显示"
                        inactive-text="隐藏"
                        @change="value => emit('configure', third, { status: value ? 'active' : 'inactive' })"
                      />
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.category-table-wrap { overflow-x: auto; }
.category-table { min-width: 760px; color: #1e293b; }
.category-row { display: grid; grid-template-columns: minmax(340px, 1fr) 132px 150px 130px; align-items: center; }
.category-header { position: relative; z-index: 2; min-height: 42px; border-bottom: 1px solid #e2e8f0; background: #fff; color: #64748b; font-size: 12px; font-weight: 700; }
.category-header > div, .category-row > div:not(.name-column) { padding: 0 12px; }
.category-group { border-bottom: 1px solid #eef2f7; }
.category-group:last-child { border-bottom: 0; }
.parent-row { min-height: 76px; background: #f8fafc; }
.child-row { min-height: 76px; border-top: 1px solid #eef2f7; background: #fff; }
.grandchild-row { min-height: 70px; border-top: 1px solid #eef2f7; background: #fcfdff; }
.parent-row:hover { background: #f1f5f9; }
.child-row:hover { background: #f8fafc; }
.grandchild-row:hover { background: #f8fafc; }
.child-drawer { display: grid; grid-template-rows: 0fr; transition: grid-template-rows .28s cubic-bezier(.4, 0, .2, 1); }
.child-drawer.expanded { grid-template-rows: 1fr; }
.child-drawer-inner { min-height: 0; overflow: hidden; }
.name-column { min-width: 0; padding: 9px 12px; }
.name-cell { display: flex; width: 100%; min-width: 0; min-height: 56px; align-items: center; gap: 10px; border: 0; border-radius: 0; background: transparent; padding: 0; color: inherit; text-align: left; }
button.name-cell { font: inherit; }
.name-cell.is-collapsible { cursor: pointer; }
.name-cell.is-collapsible:focus-visible { outline: 2px solid #93c5fd; outline-offset: 2px; }
.drawer-arrow { display: inline-flex; width: 14px; flex: 0 0 auto; align-items: center; justify-content: center; color: #64748b; transition: transform .22s ease; }
.drawer-arrow.expanded { transform: rotate(90deg); }
.child-indent { width: 22px; flex: 0 0 auto; }
.grandchild-indent { width: 58px; flex: 0 0 auto; }
.category-mark { display: inline-flex; width: 32px; height: 32px; flex: 0 0 auto; align-items: center; justify-content: center; border-radius: 6px; background: #dbeafe; color: #2563eb; }
.level-2 .category-mark { width: 28px; height: 28px; background: #f1f5f9; color: #64748b; }
.level-3 .category-mark { width: 26px; height: 26px; background: #f0fdf4; color: #15803d; }
.name-copy { min-width: 0; flex: 1; }
.name-copy strong, .name-copy > span { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.name-copy strong { color: #1e293b; font-size: 14px; font-weight: 700; }
.name-copy > span { margin-top: 4px; color: #94a3b8; font-size: 12px; }
.level-label { flex: 0 0 auto; border: 1px solid; border-radius: 4px; padding: 2px 7px; font-size: 11px; font-weight: 650; }
.level-label--first { border-color: #93c5fd; background: #dbeafe; color: #1d4ed8; }
.level-label--second { border-color: #d1d5db; background: #f3f4f6; color: #6b7280; }
.level-label--third { border-color: #bbf7d0; background: #f0fdf4; color: #15803d; }
.source-text { color: #475569; font-size: 13px; }
.sort-input { width: 112px; }
.empty-state { display: flex; min-height: 120px; align-items: center; justify-content: center; color: #909399; font-size: 14px; }

@media (prefers-reduced-motion: reduce) {
  .child-drawer, .drawer-arrow { transition: none; }
}
</style>
