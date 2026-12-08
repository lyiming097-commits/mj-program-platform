<script setup>
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { ChevronDown, Folder, GripVertical, LayoutTemplate, Pencil, Plus, Search, Trash2, Ungroup } from '@lucide/vue'
import { matchesSearch } from '../../utils/search'
import TemplatePreviewCard from './TemplatePreviewCard.vue'
import { groupTemplateVariants } from '../../utils/templateVariants'

const props = defineProps({
  categories: { type: Array, default: () => [] },
  templates: { type: Array, default: () => [] },
  loading: Boolean,
  moving: Boolean,
  moveError: { type: String, default: '' },
  moveStatus: { type: String, default: '' },
  canCreate: Boolean,
  scope: { type: String, required: true },
})
const keyword = defineModel('keyword', { type: String, default: '' })
const business = defineModel('business', { type: String, default: '' })
const emit = defineEmits(['query-change', 'open-template', 'delete-template', 'edit-preview', 'create-template', 'create-category', 'edit-category', 'delete-category', 'move-template', 'merge-template', 'ungroup-template'])
const collapsed = ref(new Set())
const hoveredTemplate = shallowRef(null)
const hoverAnchor = shallowRef(null)
const previewVisible = ref(false)
const draggedTemplate = shallowRef(null)
const dropTarget = shallowRef(null)
const desktopMedia = window.matchMedia('(min-width: 761px)')
const desktop = ref(desktopMedia.matches)
const variantSelections = ref({})
const canMove = computed(() => desktop.value && props.templates.some(row => row.can_edit))
let clickTimer
let showTimer
let hideTimer
let drag = null
let suppressClick = false

const displayedTemplates = computed(() => desktop.value ? groupTemplateVariants(props.templates, variantSelections.value) : props.templates)
const matchingTemplates = computed(() => displayedTemplates.value.filter(item => (
  (!business.value || item.business_type === business.value)
  && matchesSearch(keyword.value, [item.category_name, item.variant_display_name, ...(item.variants || [item]).map(variant => variant.name)])
)))
const groups = computed(() => {
  const categories = [...props.categories]
  if (props.templates.some(item => !item.category_id)) categories.push({ id: null, name: '未分类', can_edit: false })
  return categories.map(category => ({ ...category, templates: matchingTemplates.value.filter(item => Number(item.category_id || 0) === Number(category.id || 0)) }))
    .filter(category => draggedTemplate.value || !keyword.value.trim() || category.templates.length || matchesSearch(keyword.value, [category.name]))
})
const hasFilter = computed(() => Boolean(keyword.value.trim() || business.value))

function toggleCategory(category) {
  const next = new Set(collapsed.value)
  next.has(category.id) ? next.delete(category.id) : next.add(category.id)
  collapsed.value = next
  closePreview()
}

function keepPreviewOpen() { clearTimeout(showTimer); clearTimeout(hideTimer) }
function closePreview() { clearTimeout(showTimer); clearTimeout(hideTimer); previewVisible.value = false }
function leavePreview() {
  clearTimeout(showTimer)
  clearTimeout(hideTimer)
  hideTimer = setTimeout(() => {
    if (!document.activeElement?.closest?.('.template-preview-popover, .template-variant-select-menu')) previewVisible.value = false
  }, 220)
}
function selectVariant(id) {
  const row = hoveredTemplate.value
  if (!row?.variants?.some(variant => Number(variant.id) === Number(id))) return
  keepPreviewOpen()
  variantSelections.value = { ...variantSelections.value, [row.variant_key]: id }
  hoveredTemplate.value = displayedTemplates.value.find(item => item.variant_key === row.variant_key)
}
function showPreview(row, event, immediate = false) {
  if (drag || draggedTemplate.value || props.moving || suppressClick) return
  if (document.querySelector('.template-variant-select-menu')) return
  if (event.target.closest?.('.template-drag-handle')) return
  clearTimeout(showTimer)
  keepPreviewOpen()
  const anchor = event.currentTarget.closest('tr') || event.currentTarget
  const show = () => { hoverAnchor.value = anchor; hoveredTemplate.value = row; previewVisible.value = true }
  if (immediate) show()
  else showTimer = setTimeout(show, 180)
}
function act(action, row) { if (props.moving || draggedTemplate.value) return; closePreview(); emit(action, row) }
function dismissOutside(event) {
  if (!previewVisible.value || hoverAnchor.value?.contains(event.target) || event.target.closest?.('.template-preview-popover, .template-variant-select-menu')) return
  closePreview()
}
function dismissWithEscape(event) {
  if (event.key !== 'Escape' || document.querySelector('.template-variant-select-menu')) return
  closePreview()
  finishTemplateDrag()
}
function formatDate(value) { return value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '--' }

function startDrag(event) {
  if (event.button !== 0 || event.currentTarget.scrollWidth <= event.currentTarget.clientWidth || event.target.closest('button, input, a, .el-select')) return
  drag = { x: event.clientX, scrollLeft: event.currentTarget.scrollLeft, moved: false }
}
function moveDrag(event) {
  if (!drag) return
  const delta = event.clientX - drag.x
  if (Math.abs(delta) > 5) drag.moved = true
  if (drag.moved) { event.preventDefault(); closePreview(); event.currentTarget.scrollLeft = drag.scrollLeft - delta }
}
function endDrag() { suppressClick = Boolean(drag?.moved); drag = null }
function interceptClick(event) { if (suppressClick) { event.preventDefault(); event.stopPropagation(); suppressClick = false } }

function beginTemplateDrag(event, row) {
  if (!row.can_edit || !canMove.value || props.moving || props.loading) { event.preventDefault(); return }
  closePreview()
  drag = null
  draggedTemplate.value = row
  event.dataTransfer.effectAllowed = 'move'
  event.dataTransfer.setData('text/plain', row.name)
  event.dataTransfer.setDragImage(event.currentTarget.closest('tr'), 32, 24)
}
function finishTemplateDrag() {
  if (draggedTemplate.value) {
    suppressClick = true
    clearTimeout(clickTimer)
    clickTimer = setTimeout(() => { suppressClick = false }, 300)
  }
  draggedTemplate.value = null
  dropTarget.value = null
}
function allowTemplateDrop(event, category, row = null) {
  if (!draggedTemplate.value || props.moving || !category.id || !category.can_edit || row?.id === draggedTemplate.value.id) {
    dropTarget.value = null
    return
  }
  event.preventDefault()
  event.dataTransfer.dropEffect = 'move'
  const bounds = event.currentTarget.getBoundingClientRect()
  const sameGroup = row?.variant_key && row.variant_key === draggedTemplate.value.variant_key
  if (sameGroup) { dropTarget.value = null; return }
  const fraction = (event.clientY - bounds.top) / bounds.height
  const merge = row?.can_edit && row.business_type === draggedTemplate.value.business_type && fraction >= .28 && fraction <= .72
  dropTarget.value = {
    categoryId: category.id, anchorId: row?.id ?? null,
    placement: row ? (merge ? 'merge' : fraction < .5 ? 'before' : 'after') : 'end',
  }
}
function dropTemplate(event) {
  if (!draggedTemplate.value || !dropTarget.value) return
  event.preventDefault()
  const template = draggedTemplate.value
  const target = dropTarget.value
  collapsed.value = new Set([...collapsed.value].filter(id => id !== target.categoryId))
  finishTemplateDrag()
  if (target.placement === 'merge') {
    emit('merge-template', { template, target: matchingTemplates.value.find(row => row.id === target.anchorId) })
  } else emit('move-template', { template, ...target })
}
function scrollWhileDragging(event) {
  if (!draggedTemplate.value) return
  const element = event.currentTarget
  const bounds = element.getBoundingClientRect()
  if (event.clientY > bounds.bottom - 44) element.scrollTop += 18
  else if (event.clientY < bounds.top + 110) element.scrollTop -= 18
}
function syncDesktop(event) { desktop.value = event.matches; finishTemplateDrag() }
watch([() => props.scope, keyword, business], () => { closePreview(); finishTemplateDrag() })
onMounted(() => {
  desktopMedia.addEventListener('change', syncDesktop)
  document.addEventListener('pointerdown', dismissOutside, true)
  document.addEventListener('keydown', dismissWithEscape, true)
})
onBeforeUnmount(() => {
  closePreview()
  clearTimeout(clickTimer)
  desktopMedia.removeEventListener('change', syncDesktop)
  document.removeEventListener('pointerdown', dismissOutside, true)
  document.removeEventListener('keydown', dismissWithEscape, true)
})
</script>

<template>
  <section class="category-board" aria-label="按分类查看方案模板" :aria-busy="loading || moving">
    <div class="category-table-scroll" v-loading="loading || moving" :element-loading-text="moving ? '正在保存位置…' : '正在加载模板…'" @pointerdown="startDrag" @pointermove="moveDrag" @pointerup="endDrag" @pointerleave="endDrag" @click.capture="interceptClick" @scroll="closePreview" @dragover="scrollWhileDragging" @dragleave="!$event.currentTarget.contains($event.relatedTarget) && (dropTarget = null)" @drop.self="dropTarget = null">
      <table class="category-table">
        <colgroup><col class="col-name" /><col class="col-business" /><col class="col-content" /><col class="col-date" /><col class="col-actions" /></colgroup>
        <thead>
          <tr><th>分类 / 模板名称</th><th>业务类型</th><th>模板内容</th><th>更新时间</th><th>操作</th></tr>
          <tr class="filter-row">
            <th><label class="column-search"><Search :size="14" /><input v-model="keyword" type="search" placeholder="搜索分类、模板名称" aria-label="搜索分类、模板名称" @input="emit('query-change')" /></label></th>
            <th><el-select v-model="business" aria-label="筛选业务类型" placeholder="全部业务" size="small" @change="emit('query-change')"><el-option label="全部业务" value="" /><el-option label="产品销售" value="product" /><el-option label="项目销售" value="project" /></el-select></th>
            <th></th><th></th><th></th>
          </tr>
        </thead>
        <tbody v-for="category in groups" :key="category.id || 'uncategorized'">
          <tr class="category-row" :class="{ 'is-drop-category': dropTarget?.categoryId === category.id && !dropTarget?.anchorId }" @dragover="allowTemplateDrop($event, category)" @drop.stop="dropTemplate">
            <td colspan="5">
              <div class="category-heading">
                <button type="button" class="category-toggle" :aria-expanded="!collapsed.has(category.id)" @click="toggleCategory(category)">
                  <ChevronDown :size="15" :class="{ collapsed: collapsed.has(category.id) }" /><Folder :size="17" /><strong>{{ category.name }}</strong>
                </button>
                <span v-if="dropTarget?.categoryId === category.id && !dropTarget?.anchorId" class="drop-hint">释放以移入此分类</span>
                <div class="category-actions">
                  <el-button v-if="canCreate && category.id" text type="primary" :disabled="moving" @click="act('create-template', category)"><Plus :size="14" />添加模板</el-button>
                  <el-button v-if="category.can_edit" text :disabled="moving" @click="act('edit-category', category)"><Pencil :size="13" />重命名</el-button>
                  <el-button v-if="category.can_edit" text type="danger" :disabled="moving" @click="act('delete-category', category)"><Trash2 :size="13" />删除</el-button>
                </div>
              </div>
            </td>
          </tr>
          <tr v-for="row in category.templates" v-show="!collapsed.has(category.id)" :key="row.variant_key || row.id" :data-template-id="row.id" class="template-row" :class="{ 'is-previewed': previewVisible && hoveredTemplate?.id === row.id, 'is-dragging': draggedTemplate?.id === row.id, 'drop-before': dropTarget?.anchorId === row.id && dropTarget.placement === 'before', 'drop-after': dropTarget?.anchorId === row.id && dropTarget.placement === 'after', 'drop-merge': dropTarget?.anchorId === row.id && dropTarget.placement === 'merge' }" tabindex="0" @mouseenter="showPreview(row, $event)" @mouseleave="leavePreview" @focusin="showPreview(row, $event, true)" @focusout="leavePreview" @keydown.esc="closePreview" @keydown.enter.self="act('open-template', row)" @dblclick="act('open-template', row)" @dragover="allowTemplateDrop($event, category, row)" @drop.stop="dropTemplate">
            <td><div class="template-name-cell"><button v-if="desktop && row.can_edit" type="button" class="template-drag-handle" :draggable="!moving && !loading" :disabled="moving || loading" :aria-label="`拖动模板：${row.variant_display_name || row.name}`" title="拖动调整顺序或移至其他分类" @mouseenter="closePreview" @pointerdown.stop="closePreview" @dragstart="beginTemplateDrag($event, row)" @dragend="finishTemplateDrag" @click.stop @dblclick.stop><GripVertical :size="16" /></button><button type="button" class="template-name" :disabled="moving" @click="act('open-template', row)"><span class="template-icon"><LayoutTemplate :size="15" /></span><strong>{{ row.variant_display_name || row.name }}</strong></button></div></td>
            <td class="center"><span class="business-tag" :class="`is-${row.business_type}`">{{ row.business_type_label }}</span></td>
            <td class="center"><span v-if="row.business_type === 'project'">{{ row.classroom_count }} 类教室 · {{ row.item_count }} 种产品</span><span v-else>{{ row.item_count }} 种产品</span><span v-if="row.variants?.length > 1" class="variant-count">{{ row.variants.length }} 个版本</span><span v-if="dropTarget?.anchorId === row.id && dropTarget.placement === 'merge'" class="drop-hint">释放以合并模板版本</span></td>
            <td class="center date-cell">{{ formatDate(row.updated_at) }}</td>
            <td class="row-actions">
              <el-button v-if="desktop && row.can_edit && row.variants?.length > 1" text :disabled="moving" @click="act('ungroup-template', row)"><Ungroup :size="13" />拆出当前版本</el-button>
              <el-button v-if="row.can_edit" text type="danger" :disabled="moving" @click="act('delete-template', row)"><Trash2 :size="13" />删除</el-button>
            </td>
          </tr>
          <tr v-if="!category.templates.length" v-show="!collapsed.has(category.id)" class="group-empty-row" :class="{ 'is-drop-category': dropTarget?.categoryId === category.id && !dropTarget?.anchorId }" @dragover="allowTemplateDrop($event, category)" @drop.stop="dropTemplate"><td colspan="5">{{ hasFilter ? '该分类下没有匹配的模板' : '此分类暂无模板' }}<button v-if="canCreate && category.id && !hasFilter" type="button" :disabled="moving" @click="act('create-template', category)">添加第一个模板</button></td></tr>
        </tbody>
        <tbody v-if="!groups.length && !loading"><tr class="empty-row"><td colspan="5"><Folder :size="32" /><strong>{{ hasFilter ? '没有匹配的分类或模板' : '先新建分类，再添加模板' }}</strong><button v-if="canCreate && !hasFilter" type="button" @click="emit('create-category')"><Plus :size="14" />新建分类</button></td></tr></tbody>
      </table>
    </div>
    <p v-if="moveError" class="move-error" role="alert">{{ moveError }}</p>
    <footer><span>共 {{ matchingTemplates.length }} 个模板</span><span role="status" aria-live="polite">{{ moving ? '正在保存…' : moveStatus || (canMove ? '拖动到行边缘排序、分类标题移类，叠到行中间合并版本' : '悬浮模板行可查看简介') }}</span></footer>
    <el-popover v-if="hoveredTemplate && hoverAnchor" :visible="previewVisible" :virtual-ref="hoverAnchor" virtual-triggering placement="bottom-start" :width="760" :show-arrow="false" :persistent="false" :offset="10" :popper-style="{ padding: '0', maxWidth: 'calc(100vw - 32px)' }" popper-class="template-preview-popover" transition="template-preview">
      <TemplatePreviewCard :template="hoveredTemplate" :show-budget="desktop" :variants="desktop ? hoveredTemplate.variants || [] : []" @select-variant="selectVariant" @keep-open="keepPreviewOpen" @leave="leavePreview" @edit="act('edit-preview', $event)" />
    </el-popover>
  </section>
</template>

<style scoped>
.category-board { min-height: 0; flex: 1; display: flex; flex-direction: column; overflow: hidden; border: 1px solid #dbe5ef; border-radius: 8px; background: #fff; }
.category-table-scroll { min-height: 0; flex: 1; overflow: auto; scrollbar-width: none; }
.category-table-scroll::-webkit-scrollbar { width: 0; height: 6px; }
.category-table-scroll::-webkit-scrollbar-thumb { background: #b8c6d8; border-radius: 4px; }
.category-table { width: 100%; min-width: 980px; table-layout: fixed; border-collapse: separate; border-spacing: 0; text-align: left; }
.col-name { width: 34%; } .col-business { width: 13%; } .col-content { width: 17%; } .col-date { width: 18%; } .col-actions { width: 18%; }
.category-table th { position: sticky; top: 0; z-index: 2; height: 42px; padding: 0 14px; border-right: 1px solid #e5edf6; border-bottom: 1px solid #dbe5ef; background: #f1f6fb; color: #3f5874; font-size: 12px; font-weight: 750; }
.category-table th:not(:first-child) { text-align: center; }
.category-table td { padding: 10px 14px; border-right: 1px solid #e5edf6; border-bottom: 1px solid #e5edf6; font-size: 12px; color: #475569; }
.category-table th:last-child, .category-table td:last-child { border-right: 0; }
.filter-row th { top: 42px; height: 38px; padding: 5px 8px; background: #fff; }
.column-search { display: flex; align-items: center; gap: 6px; height: 28px; padding: 0 8px; border: 1px solid #d8e0e9; border-radius: 6px; color: #94a3b8; }
.column-search input { min-width: 0; flex: 1; border: 0; outline: 0; font: inherit; background: transparent; color: #334155; }
.column-search:focus-within { border-color: #60a5fa; }
.category-row td { padding: 0 14px 0 10px; background: #f8fafc; }
.category-heading { display: flex; align-items: center; justify-content: space-between; gap: 16px; min-height: 48px; }
.category-toggle { flex: 1; min-width: 0; display: flex; align-items: center; gap: 9px; min-height: 48px; padding: 0 8px; border: 0; background: transparent; text-align: left; color: #334155; cursor: pointer; }
.category-toggle strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 14px; font-weight: 700; }
.category-toggle > svg { flex-shrink: 0; color: #2563eb; transition: transform 160ms ease; }
.category-toggle > svg.collapsed { transform: rotate(-90deg); }
.category-actions { flex-shrink: 0; display: flex; align-items: center; gap: 4px; }
.category-actions :deep(.el-button) { padding: 5px 7px; margin: 0; font-size: 12px; }
.category-actions :deep(.el-button > span), .row-actions :deep(.el-button > span) { gap: 4px; }
.template-row { background: #fff; transition: background 140ms ease; }
.template-row:hover, .template-row.is-previewed { background: #eff6ff; }
.template-row:focus-visible, .category-toggle:focus-visible, .template-name:focus-visible { outline: 2px solid #60a5fa; outline-offset: -2px; }
.template-row td { height: 52px; }
.template-name-cell { display: flex; align-items: center; position: relative; padding-left: 26px; }
.template-name { display: flex; align-items: center; min-width: 0; width: 100%; gap: 9px; padding: 0; background: transparent; border: 0; text-align: left; cursor: pointer; }
.template-drag-handle { position: absolute; left: 0; display: grid; place-items: center; width: 22px; height: 30px; padding: 0; border: 0; border-radius: 4px; background: transparent; color: #94a3b8; cursor: grab; }
.template-drag-handle:hover { background: #dbeafe; color: #2563eb; }
.template-drag-handle:active { cursor: grabbing; }
.template-drag-handle:focus-visible { outline: 2px solid #60a5fa; outline-offset: 1px; }
.template-row.is-dragging { opacity: .45; }
.template-row.drop-before td { box-shadow: inset 0 2px #3b82f6; background: #eff6ff; }
.template-row.drop-after td { box-shadow: inset 0 -2px #3b82f6; background: #eff6ff; }
.template-row.drop-merge td { background: #dbeafe; border-top: 1px solid #60a5fa; border-bottom: 1px solid #60a5fa; }
.variant-count { display: block; margin-top: 4px; color: #2563eb; font-size: 11px; }
.is-drop-category td { background: #dbeafe !important; box-shadow: inset 0 0 0 1px #93c5fd; }
.drop-hint { color: #2563eb; font-size: 12px; white-space: nowrap; }
.move-error { flex-shrink: 0; margin: 0; padding: 9px 14px; border-top: 1px solid #fecaca; color: #b91c1c; background: #fef2f2; font-size: 12px; }
.template-icon { display: grid; flex: 0 0 26px; place-items: center; height: 26px; border-radius: 5px; background: #eff6ff; color: #2563eb; }
.template-name strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: #1d4ed8; font-size: 13px; font-weight: 650; }
.center { text-align: center; }
.date-cell { font-variant-numeric: tabular-nums; white-space: nowrap; color: #64748b !important; }
.row-actions { text-align: center; white-space: nowrap; padding-left: 5px !important; padding-right: 5px !important; }
.row-actions :deep(.el-button) { padding: 4px 5px; margin: 0; font-size: 12px; }
.business-tag { display: inline-flex; min-height: 24px; align-items: center; justify-content: center; padding: 0 10px; border: 1px solid #cbd5e1; border-radius: 5px; background: #f8fafc; color: #475569; font-size: 11px; font-weight: 650; }
.business-tag.is-product { border-color: #bfdbfe; color: #1d4ed8; background: #eff6ff; }
.group-empty-row td { height: 62px; padding-left: 64px; color: #94a3b8; }
.group-empty-row button { border: 0; background: transparent; color: #2563eb; padding: 5px 10px; margin-left: 6px; cursor: pointer; font-size: 12px; }
.empty-row td { padding: 54px 24px; text-align: center; color: #94a3b8; }
.empty-row svg { margin: 0 auto 12px; }
.empty-row strong { display: block; font-size: 14px; color: #64748b; font-weight: 500; }
.empty-row button { display: inline-flex; align-items: center; gap: 5px; padding: 8px 14px; margin-top: 18px; border: 1px solid #bfdbfe; border-radius: 7px; background: #eff6ff; color: #2563eb; cursor: pointer; }
.empty-row button svg { margin: 0; }
footer { display: flex; min-height: 42px; align-items: center; justify-content: space-between; gap: 12px; padding: 0 14px; background: #fbfdff; color: #94a3b8; border-top: 1px solid #e2e8f0; font-size: 11px; }
@media (max-width: 760px) { .category-board { min-height: 420px; } footer span:last-child { display: none; } }
</style>

<style>
.template-preview-popover.el-popover.el-popper {
  overflow: hidden;
  border: 1px solid #dbe7f5;
  border-radius: 14px;
  background: #fff;
  box-shadow: 0 16px 48px rgba(30, 58, 138, .12), 0 3px 10px rgba(30, 58, 138, .05);
}
.template-preview-enter-active { transition: opacity 200ms ease; }
.template-preview-leave-active { transition: opacity 140ms ease; pointer-events: none; }
.template-preview-enter-active .preview-card { transition: transform 200ms cubic-bezier(.22, 1, .36, 1); }
.template-preview-leave-active .preview-card { transition: transform 140ms ease; }
.template-preview-enter-from, .template-preview-leave-to { opacity: 0; }
.template-preview-enter-from .preview-card, .template-preview-leave-to .preview-card { transform: translateY(-6px); }
.template-preview-enter-from[data-popper-placement^="top"] .preview-card,
.template-preview-leave-to[data-popper-placement^="top"] .preview-card { transform: translateY(6px); }
@media (prefers-reduced-motion: reduce) {
  .template-preview-enter-active, .template-preview-leave-active,
  .template-preview-enter-active .preview-card, .template-preview-leave-active .preview-card { transition-duration: 1ms; }
  .template-preview-enter-from .preview-card, .template-preview-leave-to .preview-card { transform: none; }
}
</style>
