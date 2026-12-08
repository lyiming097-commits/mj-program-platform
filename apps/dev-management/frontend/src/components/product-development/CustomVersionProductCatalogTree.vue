<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { ArrowDown, ArrowUp, Ban, ChevronRight, FolderInput, FolderPlus, PackagePlus, Pencil, Plus, RotateCcw, Trash2 } from "@lucide/vue";
import "./product-catalog-context-menu.css";

import { customCatalogActions } from "./custom-catalog-maintenance.js";
import ProductCatalogCardSummary from "./ProductCatalogCardSummary.vue";
import {
  getVersionWorkspaceStorage,
  loadVersionCatalogExpansion,
  saveVersionCatalogExpansion,
} from "./version-workspace-state";

const props = defineProps({
  tree: { type: Array, default: () => [] },
  records: { type: Array, default: () => [] },
  canManage: { type: Boolean, default: false },
  busy: { type: Boolean, default: false },
  active: { type: Boolean, default: true },
  selectedProductId: { type: [String, Number], default: null },
  treeStates: { type: Object, default: () => ({}) },
});
const emit = defineEmits(["select-product", "load-tree", "maintain"]);
const browserStorage = getVersionWorkspaceStorage(typeof window === "undefined" ? null : window);
const expanded = reactive(loadVersionCatalogExpansion(browserStorage));
const MAX_VISUAL_DEPTH = 8;

function isExpanded(node) {
  return Boolean(expanded[node.key]);
}

function toggle(node) {
  if (!node.children?.length && !node.canLoad) return;
  if (isExpanded(node)) delete expanded[node.key];
  else expanded[node.key] = true;
  saveVersionCatalogExpansion(browserStorage, expanded);
}

watch(() => [props.tree, { ...expanded }], () => {
  props.tree.forEach((node) => {
    const state = props.treeStates[node.treeId];
    if (node.canLoad && isExpanded(node) && !state?.loading && !state?.error) emit("load-tree", node.treeId);
  });
}, { immediate: true });

function containsProduct(node) {
  if (node.kind === "product") {
    return Number(node.product?.customProductId) === Number(props.selectedProductId);
  }
  return (node.children || []).some(containsProduct);
}

function appendVisibleNodes(nodes, depth, rows) {
  nodes.forEach((node) => {
    rows.push({ node, depth });
    if (node.kind !== "product" && isExpanded(node)) {
      appendVisibleNodes(node.children || [], depth + 1, rows);
    }
  });
  return rows;
}

const visibleNodes = computed(() => appendVisibleNodes(props.tree, 0, []));

function nodeTypeLabel(node) {
  if (node.kind === "tree") return "自定义产品树";
  return node.levelLabel || (node.kind === "domain" ? "产品域" : "目录");
}

function nodeStateLabel(node) {
  if (node.isHistorical) return "历史";
  if (node.inactive) return "已停用";
  return "";
}

function nodeSummary(node) {
  return [nodeTypeLabel(node), nodeStateLabel(node), `${node.productCount} 个产品`]
    .filter(Boolean)
    .join(" · ");
}

function expansionLabel(node) {
  if (!node.children?.length && !node.canLoad) return `${nodeTypeLabel(node)}${node.name}，暂无下级内容`;
  return `${isExpanded(node) ? "收起" : "展开"}${nodeTypeLabel(node)}${node.name}，${node.productCount} 个产品`;
}

function productStatus(product) {
  if (product?.isHistorical) return "历史";
  return product?.lifecycle || (product?.isActive === false ? "已失效" : "有效");
}
const menu = ref(null);
const menuRef = ref(null);
let menuTrigger = null;
const actionsFor = node => customCatalogActions(node, props.records, props.canManage && props.active);
function actionIcon(item) {
  if (item.id.startsWith('edit-')) return Pencil;
  if (item.id.startsWith('delete-')) return Trash2;
  if (item.id === 'move-node') return FolderInput;
  if (item.id === 'move-up') return ArrowUp;
  if (item.id === 'move-down') return ArrowDown;
  if (item.id.startsWith('toggle-')) return item.label.startsWith('恢复') ? RotateCcw : Ban;
  return item.id.endsWith('-product') ? PackagePlus : FolderPlus;
}
function startsActionSection(item) {
  return item.id === 'move-node' || item.id === 'move-up' && !menu.value?.actions.some(action => action.id === 'move-node');
}
function closeMenu(restoreFocus = false) {
  const trigger = menuTrigger;
  menu.value = null;
  menuTrigger = null;
  if (restoreFocus && trigger?.isConnected) nextTick(() => trigger.focus?.());
}
async function openMenu(node, event, fromKeyboard = false) {
  const actions = actionsFor(node);
  if (!actions.length || props.busy) return;
  event.preventDefault();
  event.stopPropagation();
  menuTrigger = event.currentTarget.matches('button, [tabindex]') ? event.currentTarget
    : event.target.closest('button:not([disabled]), [tabindex]')
      || event.currentTarget.querySelector('button:not([disabled])');
  const rect = menuTrigger?.getBoundingClientRect();
  const keyboard = fromKeyboard || !event.clientX && !event.clientY;
  menu.value = { node, actions, x: keyboard ? rect?.left || 8 : event.clientX, y: keyboard ? rect?.bottom || 8 : event.clientY };
  await nextTick();
  if (!menu.value || !menuRef.value) return;
  const bounds = menuRef.value.getBoundingClientRect();
  menu.value.x = Math.max(8, Math.min(menu.value.x, window.innerWidth - bounds.width - 8));
  menu.value.y = Math.max(8, Math.min(menu.value.y, window.innerHeight - bounds.height - 8));
  menuRef.value.querySelector('button:not([disabled])')?.focus();
}
function handleNodeKeydown(node, event) {
  if (event.key === 'ContextMenu' || event.shiftKey && event.key === 'F10') openMenu(node, event, true);
}
function openBlankMenu(event) {
  if (event.target.closest('.custom-version-row, button')) return;
  openMenu(null, event);
}
function handleBlankKeydown(event) { handleNodeKeydown(null, event); }
function handleContextKeydown(event) {
  if (event.key === 'Escape' || event.key === 'Tab') {
    if (event.key === 'Escape') event.preventDefault();
    event.stopPropagation();
    closeMenu(true);
    return;
  }
  const items = [...(menuRef.value?.querySelectorAll('button:not([disabled])') || [])];
  if (!['ArrowUp', 'ArrowDown', 'Home', 'End'].includes(event.key) || !items.length) return;
  event.preventDefault();
  const index = items.indexOf(document.activeElement);
  const next = event.key === 'Home' ? 0 : event.key === 'End' ? items.length - 1
    : (index + (event.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
  items[next].focus();
}
function runAction(item) {
  if (item.disabled || !menu.value || props.busy) return;
  const { node } = menu.value;
  const trigger = menuTrigger;
  closeMenu();
  trigger?.focus?.({ preventScroll: true });
  emit('maintain', { actionId: item.id, treeId: node?.treeId, nodeId: node?.rawNodeId, trigger });
}
function createTree(event) {
  if (props.busy) return;
  closeMenu();
  emit('maintain', { actionId: 'create-tree', trigger: event.currentTarget });
}
function outside(event) { if (menu.value && !menuRef.value?.contains(event.target)) closeMenu(); }
function viewportChanged(event) {
  if (!(event?.target instanceof Node) || !menuRef.value?.contains(event.target)) closeMenu(true);
}
watch(() => [props.active, props.canManage, props.busy], () => closeMenu());
watch(() => props.tree, () => {
  if (!menu.value) return;
  const actions = actionsFor(menu.value.node);
  if (!actions.length) closeMenu(true);
  else menu.value.actions = actions;
});
onMounted(() => {
  document.addEventListener('pointerdown', outside, true);
  window.addEventListener('scroll', viewportChanged, true);
  window.addEventListener('resize', viewportChanged);
});
onBeforeUnmount(() => {
  closeMenu();
  document.removeEventListener('pointerdown', outside, true);
  window.removeEventListener('scroll', viewportChanged, true);
  window.removeEventListener('resize', viewportChanged);
});
</script>

<template>
  <section class="custom-version-catalog-region" :class="{ 'is-manageable': canManage }" :tabindex="canManage ? 0 : undefined"
    :aria-label="canManage ? '自定义产品树维护区域' : undefined"
    @contextmenu="openBlankMenu" @keydown.self="handleBlankKeydown">
  <nav v-if="tree.length" class="custom-version-catalog" aria-label="自定义产品树分级目录">
    <div
      v-for="row in visibleNodes"
      :key="row.node.key"
      class="custom-version-row"
      @contextmenu="openMenu(row.node, $event)"
      :class="{ 'is-nested': row.depth > 0 }"
      :style="{ '--custom-version-depth': Math.min(row.depth, MAX_VISUAL_DEPTH) }"
    >
      <button
        v-if="row.node.kind !== 'product'"
        type="button"
        class="custom-version-directory"
        :class="{
          'contains-active': containsProduct(row.node),
          inactive: row.node.inactive,
          'is-historical': row.node.isHistorical,
        }"
        :disabled="!row.node.children.length && !row.node.canLoad && !canManage"
        :aria-expanded="row.node.children.length || row.node.canLoad ? isExpanded(row.node) : undefined"
        :aria-label="expansionLabel(row.node)"
        :aria-haspopup="actionsFor(row.node).length ? 'menu' : undefined"
        data-ai-action="version.catalog.toggle-directory"
        @click="toggle(row.node)"
        @keydown="handleNodeKeydown(row.node, $event)"
      >
        <span class="custom-version-toggle" aria-hidden="true">
          <ChevronRight :size="15" :class="{ 'is-expanded': isExpanded(row.node) }" />
        </span>
        <span class="custom-version-directory-copy">
          <strong :title="row.node.name">{{ row.node.name }}</strong>
          <small :title="nodeSummary(row.node)">{{ nodeSummary(row.node) }}</small>
        </span>
      </button>

      <button
        v-else
        type="button"
        class="custom-version-product"
        :class="{
          active: Number(row.node.product.customProductId) === Number(selectedProductId),
          inactive: !row.node.product.isActive,
        }"
        :aria-pressed="Number(row.node.product.customProductId) === Number(selectedProductId)"
        :aria-haspopup="actionsFor(row.node).length ? 'menu' : undefined"
        :aria-label="`选择自定义产品：${row.node.product.abbr || row.node.product.name}；状态 ${productStatus(row.node.product)}；${row.node.versionCount == null ? '版本数待加载' : `${row.node.versionCount} 个版本`}`"
        :data-ai-entity-id="row.node.product.customProductId"
        data-ai-action="version.catalog.select-custom-product"
        @click="emit('select-product', row.node.product)"
        @keydown="handleNodeKeydown(row.node, $event)"
      >
        <ProductCatalogCardSummary :product="row.node.product" show-status />
        <span class="custom-version-product-count"><strong>{{ row.node.versionCount ?? '—' }}</strong><small>版本</small></span>
      </button>
      <div v-if="row.node.kind === 'tree' && isExpanded(row.node) && treeStates[row.node.treeId]?.loading" class="pd-api-state" role="status">正在加载该产品树...</div>
      <div v-if="row.node.kind === 'tree' && isExpanded(row.node) && treeStates[row.node.treeId]?.error" class="pd-api-state offline" role="alert"><span>{{ treeStates[row.node.treeId].error }}</span><button type="button" class="pd-text-button" data-ai-action="version.catalog.retry-tree" @click="emit('load-tree', row.node.treeId)">重试</button></div>
    </div>
  </nav>
  <div v-else class="custom-version-empty">暂无自定义产品树或历史产品</div>
  <button v-if="canManage" type="button" class="custom-version-create" :disabled="busy"
    @click="createTree"><Plus :size="14" aria-hidden="true" />新建产品目录树</button>
  </section>
  <Teleport to="body">
    <div v-if="menu" ref="menuRef" class="custom-version-context-menu product-catalog-context-menu" role="menu"
      :aria-label="`${menu.node?.name || '自定义产品树'}维护操作`"
      :style="{ left: `${menu.x}px`, top: `${menu.y}px` }" @keydown="handleContextKeydown">
      <button v-for="item in menu.actions" :key="item.id" type="button" role="menuitem" tabindex="-1"
        :disabled="item.disabled" :class="{ 'is-danger-action': item.id.startsWith('delete-'), 'is-section-start': startsActionSection(item) }"
        :data-ai-action="`version.catalog.${item.id}`" @click="runAction(item)">
        <component :is="actionIcon(item)" :size="15" aria-hidden="true" />
        <span>{{ item.label }}</span>
      </button>
    </div>
  </Teleport>
</template>

<style scoped>
.custom-version-catalog-region.is-manageable { min-height:100%; }
.custom-version-create:focus-visible { outline:2px solid #2563eb; outline-offset:2px; }
.custom-version-create { display:inline-flex; align-items:center; gap:6px; min-height:34px; margin:10px 8px; border:1px solid #d6dde6; border-radius:6px; padding:0 10px; background:#fff; color:#475569; cursor:pointer; font-size:12px; }
.custom-version-create:disabled { opacity:.45; cursor:not-allowed; }
.custom-version-catalog { --custom-version-card-max-width: 286px; display: grid; min-width: 0; gap: 4px; }
.custom-version-row { position: relative; min-width: 0; padding-left: calc(var(--custom-version-depth) * 12px); }
.custom-version-row.is-nested::before { position: absolute; top: 0; bottom: 0; left: calc((var(--custom-version-depth) * 12px) - 6px); width: 1px; background: #dfe5ec; content: ""; }
.custom-version-directory { display: grid; width: 100%; min-width: 0; min-height: 42px; grid-template-columns: 20px minmax(0, 1fr); align-items: center; gap: 7px; border: 1px solid transparent; border-radius: 6px; background: transparent; padding: 6px 8px; color: #475569; cursor: pointer; text-align: left; }
.custom-version-directory:hover:not(:disabled), .custom-version-directory.contains-active { border-color: #cbdafa; background: #f7faff; }
.custom-version-directory:focus-visible, .custom-version-product:focus-visible { position: relative; z-index: 1; outline: 2px solid #246bfe; outline-offset: 2px; }
.custom-version-directory:disabled { cursor: default; }
.custom-version-directory.is-historical { border-style: dashed; opacity: .72; }
.custom-version-directory.inactive { opacity: .72; }
.custom-version-toggle { display: inline-flex; width: 20px; height: 20px; align-items: center; justify-content: center; color: #64748b; }
.custom-version-toggle svg { transition: transform .16s ease; }
.custom-version-toggle svg.is-expanded { transform: rotate(90deg); }
.custom-version-directory:disabled .custom-version-toggle { opacity: .32; }
.custom-version-directory-copy { min-width: 0; }
.custom-version-directory-copy strong, .custom-version-directory-copy small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.custom-version-directory-copy strong { color: #39465a; font-size: 12px; font-weight: 760; }
.custom-version-directory-copy small { margin-top: 2px; color: #718096; font-size: 10px; }
.custom-version-product { display: grid; width: 100%; max-width: var(--custom-version-card-max-width); min-height: 70px; grid-template-columns: minmax(0, 1fr) 42px; overflow: hidden; border: 1px solid #cfd4dc; border-radius: 4px; background: #fff; padding: 0; text-align: left; cursor: pointer; }
.custom-version-product:hover { border-color: #8daaf0; background: #f8faff; }
.custom-version-product.active { border-color: #246bfe; box-shadow: 0 0 0 2px rgb(36 107 254 / 13%); }
.custom-version-product.inactive { border-style: dashed; opacity: .7; }
.custom-version-product > :deep(.product-catalog-card-summary) { padding: 8px 7px 8px 9px; }
.custom-version-product-count { display: flex; height: 100%; align-items: center; justify-content: center; gap: 2px; border-left: 1px solid #e3e6eb; color: #246bfe; }
.custom-version-product-count strong, .custom-version-product-count small { font-size: 9px; font-weight: 800; }
.custom-version-empty { padding: 44px 16px; color: #94a3b8; font-size: 12px; text-align: center; }
</style>
