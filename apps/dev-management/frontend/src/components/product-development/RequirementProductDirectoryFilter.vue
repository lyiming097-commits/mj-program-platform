<script setup>
import { Check, ChevronDown, ChevronRight, Package, Search, X } from "@lucide/vue";
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";
import FilterCountBadge from "./FilterCountBadge.vue";

import {
  findProductDirectoryPickerNode,
  findProductDirectoryPickerRoot,
  flattenProductDirectoryPickerItems,
} from "./requirement-product-directory-filter.js";

const props = defineProps({
  items: { type: Array, default: () => [] },
  showCounts: Boolean,
  counts: { type: Object, default: null },
  resultCount: { type: Number, default: null },
  countUnit: { type: String, default: "条需求" },
  resultDescription: { type: String, default: "" },
  countsLoading: Boolean,
  countsError: Boolean,
  selectedKey: { type: String, default: "archive" },
  loading: { type: Boolean, default: false },
  error: { type: String, default: "" },
  mode: { type: String, default: "filter" },
  fallbackLabel: { type: String, default: "" },
  multiple: { type: Boolean, default: false },
  selectedKeys: { type: Array, default: () => [] },
  selectableKeys: { type: Array, default: null },
});

const emit = defineEmits(["select", "expand-tree", "retry-tree", "retry-roots"]);

const rootRef = ref(null);
const triggerRef = ref(null);
const searchRef = ref(null);
const menuRef = ref(null);
const open = ref(false);
const query = ref("");
const expandedKeys = ref(new Set());
// Explicit collapses take precedence over delayed current-path discovery.
const collapsedKeys = new Set();
const failedThumbnailKeys = ref(new Set());
const controlId = useId();
const treeId = `${controlId}-tree`;
const ownershipMode = computed(() => props.mode === "ownership" || props.mode === "parent");
const selectableKeySet = computed(() => props.selectableKeys == null
  ? null : new Set(props.selectableKeys.map(String)));

const exactSelectedNode = computed(() => (
  findProductDirectoryPickerNode(props.items, props.selectedKey) || null
));
const selectedNode = computed(() => {
  if (exactSelectedNode.value) return exactSelectedNode.value;
  if (ownershipMode.value) return null;
  const customRootKey = props.selectedKey.match(/^(custom:\d+)(?::node:\d+)?$/)?.[1];
  return (customRootKey && findProductDirectoryPickerNode(props.items, customRootKey))
    || props.items[0]
    || null;
});
const activeSelectedKey = computed(() => selectedNode.value?.key || "");
const selectedLabel = computed(() => selectedNode.value?.displayLabel || props.fallbackLabel
  || (props.mode === "parent" ? "请选择归属目录" : ownershipMode.value ? "请选择产品域、目录或产品" : "请选择产品目录"));
const selectedRootNode = computed(() => (
  findProductDirectoryPickerRoot(props.items, exactSelectedNode.value?.key) || null
));
const canClear = computed(() => Boolean(
  !ownershipMode.value
  && exactSelectedNode.value
  && selectedRootNode.value
  && exactSelectedNode.value.key !== selectedRootNode.value.key
));
const visibleRows = computed(() => flattenProductDirectoryPickerItems(props.items, {
  expandedKeys: expandedKeys.value,
  query: query.value,
}));

function replaceExpanded(next) {
  expandedKeys.value = new Set(next);
}

function expandSelectedAncestors() {
  const next = new Set(expandedKeys.value);
  let current = selectedNode.value;
  if (!current && ownershipMode.value) {
    const rootKey = props.selectedKey.match(/^custom:\d+/)?.[0] || "archive";
    if (!collapsedKeys.has(rootKey) && findProductDirectoryPickerNode(props.items, rootKey)) next.add(rootKey);
  }
  while (current?.parentKey) {
    if (!collapsedKeys.has(current.parentKey)) next.add(current.parentKey);
    current = findProductDirectoryPickerNode(props.items, current.parentKey);
  }
  replaceExpanded(next);
}

function addOpenListeners() {
  document.addEventListener("pointerdown", handleDocumentPointerDown, true);
  document.addEventListener("focusin", handleDocumentFocusIn, true);
}

function removeOpenListeners() {
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
  document.removeEventListener("focusin", handleDocumentFocusIn, true);
}

async function openMenu() {
  if (open.value) return;
  query.value = "";
  expandSelectedAncestors();
  open.value = true;
  addOpenListeners();
  await nextTick();
  searchRef.value?.focus();
}

function closeMenu({ restoreFocus = false } = {}) {
  if (!open.value) return;
  open.value = false;
  query.value = "";
  removeOpenListeners();
  if (restoreFocus) nextTick(() => triggerRef.value?.focus());
}

function toggleMenu() {
  if (open.value) closeMenu();
  else void openMenu();
}

function handleTriggerEscape(event) {
  if (!open.value) {
    if (props.mode !== "parent" && !props.multiple) event.preventDefault();
    return;
  }
  event.preventDefault();
  closeMenu({ restoreFocus: true });
}

function selectNode(node) {
  if (props.multiple && node.isHistorical && !isNodeSelected(node)) return;
  if (props.mode === "parent" && node.isProduct) return;
  if (ownershipMode.value && !node.parentKey) {
    query.value = "";
    toggleNode(node);
    focusRowByKey(node.key);
    return;
  }
  if (selectableKeySet.value && !selectableKeySet.value.has(node.key)) return;
  emit("select", node.scope);
  if (!props.multiple) closeMenu({ restoreFocus: true });
}

function isNodeSelected(node) {
  return props.multiple ? props.selectedKeys.includes(node.key) : node.key === activeSelectedKey.value;
}

function clearSelection() {
  if (!canClear.value || !selectedRootNode.value) return;
  emit("select", selectedRootNode.value.scope);
  query.value = "";
  if (open.value) {
    closeMenu({ restoreFocus: true });
    return;
  }
  nextTick(() => triggerRef.value?.focus?.({ preventScroll: true }));
}

function toggleNode(node) {
  if (!node.hasChildren && !node.loadTreeId) return;
  const next = new Set(expandedKeys.value);
  if (next.has(node.key)) {
    next.delete(node.key);
    collapsedKeys.add(node.key);
  } else {
    next.add(node.key);
    collapsedKeys.delete(node.key);
    if (node.loadTreeId && !node.loaded && !node.loading && !node.error) {
      emit("expand-tree", node.loadTreeId);
    }
  }
  replaceExpanded(next);
}

function retryTree(node) {
  emit("retry-tree", node.loadTreeId);
}

function thumbnailFailureKey(node) {
  return `${node?.key || ""}\n${node?.thumbnailUrl || ""}`;
}

function showThumbnail(node) {
  return Boolean(
    node?.isProduct
    && node?.thumbnailUrl
    && !failedThumbnailKeys.value.has(thumbnailFailureKey(node)),
  );
}

function handleThumbnailError(node) {
  const next = new Set(failedThumbnailKeys.value);
  next.add(thumbnailFailureKey(node));
  failedThumbnailKeys.value = next;
}

function rowButtons() {
  return [...(menuRef.value?.querySelectorAll("[data-product-directory-row]") || [])];
}

function focusRow(index) {
  const buttons = rowButtons();
  if (!buttons.length) return;
  buttons[Math.min(Math.max(index, 0), buttons.length - 1)]?.focus();
}

function focusRowByKey(key) {
  const index = visibleRows.value.findIndex((row) => row.key === key);
  if (index >= 0) nextTick(() => focusRow(index));
}

function handleSearchKeydown(event) {
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopPropagation();
    closeMenu({ restoreFocus: true });
    return;
  }
  if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
    event.preventDefault();
    const lastIndex = visibleRows.value.length - 1;
    focusRow(event.key === "ArrowUp" || event.key === "End" ? lastIndex : 0);
    return;
  }
  if (event.key === "Enter" && visibleRows.value.length === 1) {
    event.preventDefault();
    selectNode(visibleRows.value[0]);
  }
}

function handleRowKeydown(node, event) {
  const index = visibleRows.value.findIndex((row) => row.key === node.key);
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopPropagation();
    closeMenu({ restoreFocus: true });
  } else if (event.key === "ArrowDown") {
    event.preventDefault();
    focusRow(index + 1);
  } else if (event.key === "ArrowUp") {
    event.preventDefault();
    if (index <= 0) searchRef.value?.focus();
    else focusRow(index - 1);
  } else if (event.key === "Home") {
    event.preventDefault();
    focusRow(0);
  } else if (event.key === "End") {
    event.preventDefault();
    focusRow(visibleRows.value.length - 1);
  } else if (event.key === "ArrowRight" && !query.value && (node.hasChildren || node.loadTreeId)) {
    event.preventDefault();
    if (!expandedKeys.value.has(node.key)) toggleNode(node);
    else if (node.children[0]) focusRowByKey(node.children[0].key);
  } else if (event.key === "ArrowLeft" && !query.value) {
    event.preventDefault();
    if (expandedKeys.value.has(node.key)) toggleNode(node);
    else if (node.parentKey) focusRowByKey(node.parentKey);
  }
}

function handleDocumentPointerDown(event) {
  if (open.value && !rootRef.value?.contains(event.target)) closeMenu();
}

function handleDocumentFocusIn(event) {
  if (open.value && !rootRef.value?.contains(event.target)) closeMenu();
}

function rowTabIndex(node, index) {
  const selectedVisible = visibleRows.value.some((row) => row.key === activeSelectedKey.value);
  return (selectedVisible ? node.key === activeSelectedKey.value : index === 0) ? 0 : -1;
}

watch(() => props.selectedKey, () => {
  collapsedKeys.clear();
  if (open.value) expandSelectedAncestors();
});

watch(() => props.items, () => {
  if (open.value) expandSelectedAncestors();
}, { deep: false });

onBeforeUnmount(removeOpenListeners);
</script>

<template>
  <div ref="rootRef" class="requirement-product-directory-filter" :class="{ 'is-open': open, 'has-clear': canClear }">
    <button
      ref="triggerRef"
      type="button"
      class="product-directory-trigger"
      aria-haspopup="tree"
      :aria-expanded="open"
      :aria-controls="treeId"
      :aria-describedby="showCounts ? `${controlId}-result-count` : undefined"
      :aria-label="`${mode === 'parent' ? '选择软件产品归属目录' : ownershipMode ? '选择产品归属' : '筛选产品目录'}，当前为${selectedLabel}`"
      :data-ai-action="mode === 'parent' ? 'software-product.directory.select' : undefined"
      @click="toggleMenu"
      @keydown.esc="handleTriggerEscape"
      @keydown.down.prevent="openMenu"
    >
      <span v-if="showCounts" class="sr-only">当前匹配结果</span>
      <span class="product-directory-trigger-label">{{ ownershipMode ? '产品归属' : '产品目录' }}</span>
      <span class="product-directory-trigger-value" :title="selectedLabel">{{ selectedLabel }}</span>
      <FilterCountBadge v-if="showCounts" :count="resultCount" :unit="countUnit" :description="resultDescription" :loading="countsLoading" :error="countsError" :description-id="`${controlId}-result-count`" />
      <ChevronDown class="product-directory-trigger-chevron" :size="14" aria-hidden="true" />
    </button>
    <button
      v-if="canClear"
      type="button"
      class="product-directory-clear"
      title="清除产品目录筛选"
      aria-label="清除产品目录筛选"
      @mousedown.prevent.stop
      @click.stop="clearSelection"
    >
      <X :size="13" aria-hidden="true" />
    </button>

    <DevManagementLayerTransition kind="popover">
      <div v-if="open" ref="menuRef" class="product-directory-menu">
      <label class="product-directory-search">
        <Search :size="14" aria-hidden="true" />
        <input
          ref="searchRef"
          v-model="query"
          type="search"
          aria-label="搜索产品目录"
          placeholder="搜索目录、层级、产品名称或编码"
          @keydown="handleSearchKeydown"
        />
      </label>

      <ul :id="treeId" class="product-directory-tree" role="tree" :aria-multiselectable="multiple || undefined" :aria-label="ownershipMode ? '选择产品归属目录' : '产品目录筛选范围'">
        <li
          v-for="(node, index) in visibleRows"
          :id="`${controlId}-node-${index}`"
          :key="node.key"
          class="product-directory-treeitem"
          :class="{ 'is-selected': isNodeSelected(node) }"
          role="treeitem"
          :aria-level="node.depth"
          :aria-selected="isNodeSelected(node)"
          :aria-expanded="node.hasChildren || node.loadTreeId ? expandedKeys.has(node.key) : undefined"
        >
          <div class="product-directory-row" :style="{ '--directory-depth': node.depth }">
            <button
              v-if="!query && (node.hasChildren || node.loadTreeId)"
              type="button"
              class="product-directory-expand"
              :title="expandedKeys.has(node.key) ? `收起${node.label}` : `展开${node.label}`"
              :aria-label="expandedKeys.has(node.key) ? `收起${node.label}` : `展开${node.label}`"
              :aria-expanded="expandedKeys.has(node.key)"
              tabindex="-1"
              @mousedown.prevent
              @click="toggleNode(node)"
            >
              <ChevronRight :size="14" aria-hidden="true" />
            </button>
            <span v-else class="product-directory-expand-placeholder" aria-hidden="true" />

            <button
              type="button"
              class="product-directory-select"
              :class="{ 'is-product': node.isProduct, 'is-unavailable': selectableKeySet && !selectableKeySet.has(node.key) }"
              :aria-describedby="showCounts ? `${controlId}-count-${index}` : undefined"
              data-product-directory-row
              :tabindex="rowTabIndex(node, index)"
              :aria-disabled="selectableKeySet && !selectableKeySet.has(node.key) || props.multiple && node.isHistorical && !isNodeSelected(node) || undefined"
              :title="selectableKeySet && !selectableKeySet.has(node.key) ? `${node.displayLabel}（不可作为移动目标）` : node.displayLabel"
              @mousedown.prevent
              @click="selectNode(node)"
              @keydown="handleRowKeydown(node, $event)"
            >
              <span v-if="node.isProduct" class="product-directory-thumbnail" aria-hidden="true">
                <img
                  v-if="showThumbnail(node)"
                  :src="node.thumbnailUrl"
                  alt=""
                  @error="handleThumbnailError(node)"
                />
                <Package v-else :size="18" />
              </span>
              <span class="product-directory-node-copy">
                <strong>{{ node.label }}</strong>
                <small>{{ query ? node.displayLabel : node.metaLabel }}</small>
              </span>
              <FilterCountBadge v-if="showCounts" :count="counts ? Object.hasOwn(counts, node.key) ? counts[node.key] : 0 : null" :unit="countUnit" :loading="countsLoading" :error="countsError" :description-id="`${controlId}-count-${index}`" />
              <Check v-if="isNodeSelected(node)" :size="14" aria-hidden="true" />
            </button>
          </div>

          <div v-if="!query && expandedKeys.has(node.key) && node.loading" class="product-directory-node-state" role="status">
            正在读取{{ node.label }}...
          </div>
          <div v-else-if="!query && expandedKeys.has(node.key) && node.error" class="product-directory-node-state is-error" role="alert">
            <span>{{ node.error }}</span>
            <button type="button" @mousedown.prevent @click="retryTree(node)">重试</button>
          </div>
          <div
            v-else-if="!query && expandedKeys.has(node.key) && node.loaded && node.loadTreeId && !node.children.length"
            class="product-directory-node-state"
          >
            {{ ownershipMode ? '暂无可选择节点' : '暂无可筛选节点' }}
          </div>
        </li>
      </ul>

      <div v-if="loading" class="product-directory-state" role="status">正在读取产品目录...</div>
      <div v-else-if="error" class="product-directory-state is-error" role="alert">
        <span>{{ error }}</span>
        <button type="button" @mousedown.prevent @click="emit('retry-roots')">重试</button>
      </div>
      <div v-else-if="!visibleRows.length" class="product-directory-state">无匹配目录</div>
      </div>
    </DevManagementLayerTransition>
  </div>
</template>

<style scoped>
.requirement-product-directory-filter {
  --product-directory-product-row-height: 46px;
  --product-directory-thumbnail-size: 34px;
  position: relative;
  min-width: 0;
  color: #334155;
}

.product-directory-trigger {
  position: relative;
  display: flex;
  width: 100%;
  height: 34px;
  min-width: 0;
  align-items: center;
  gap: 7px;
  border: 1px solid #cfd8e3;
  border-radius: 7px;
  background: #ffffff;
  padding: 0 30px 0 10px;
  color: #334155;
  cursor: pointer;
  font: inherit;
  text-align: left;
  transition: border-color 120ms ease, box-shadow 120ms ease;
}

.requirement-product-directory-filter.has-clear .product-directory-trigger { padding-right: 58px; }

.requirement-product-directory-filter.is-open .product-directory-trigger,
.product-directory-trigger:focus-visible {
  border-color: var(--pd-filter-focus-border, #246bfe);
  outline: 0;
  box-shadow: var(--pd-filter-focus-ring, 0 0 0 3px rgb(36 107 254 / 12%));
}

.product-directory-trigger-label {
  flex: 0 0 auto;
  color: #64748b;
  font-size: 12px;
  white-space: nowrap;
}

.product-directory-trigger-value {
  min-width: 0;
  flex: 1 1 auto;
  overflow: hidden;
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.product-directory-trigger-chevron {
  position: absolute;
  right: 8px;
  color: #64748b;
  transition: transform 120ms ease;
}

.requirement-product-directory-filter.is-open .product-directory-trigger-chevron {
  transform: rotate(180deg);
}

.product-directory-clear {
  position: absolute;
  top: 6px;
  right: 30px;
  z-index: 1;
  display: inline-flex;
  width: 22px;
  height: 22px;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 4px;
  background: transparent;
  padding: 0;
  color: #94a3b8;
  cursor: pointer;
}

.product-directory-clear:hover,
.product-directory-clear:focus-visible { background: #eef2f6; color: #475569; }
.product-directory-clear:focus-visible { outline: 2px solid var(--pd-filter-focus-outline, rgb(36 107 254 / 35%)); outline-offset: 1px; }

.product-directory-menu {
  position: absolute;
  top: calc(100% + 6px);
  left: 0;
  z-index: 120;
  display: grid;
  width: min(520px, calc(var(--platform-layout-width, 100vw) - 32px));
  max-height: min(470px, calc(100dvh - 120px));
  grid-template-rows: auto minmax(0, 1fr) auto;
  gap: 6px;
  border: 1px solid #d8e0ea;
  border-radius: 8px;
  background: #ffffff;
  padding: 7px;
  box-shadow: 0 12px 28px rgb(15 23 42 / 14%);
}

.product-directory-search {
  display: flex;
  height: 34px;
  align-items: center;
  gap: 7px;
  border: 1px solid #d8e0ea;
  border-radius: 6px;
  padding: 0 9px;
  color: #94a3b8;
}

.product-directory-search:focus-within {
  border-color: var(--pd-filter-focus-border, #246bfe);
  box-shadow: var(--pd-filter-focus-ring, 0 0 0 3px rgb(36 107 254 / 12%));
}

.product-directory-search input {
  min-width: 0;
  width: 100%;
  height: 100%;
  border: 0;
  outline: 0;
  background: transparent;
  color: #334155;
  font: inherit;
  font-size: 13px;
}

.product-directory-search input::-webkit-search-cancel-button { display: none; }
.product-directory-tree { min-height: 0; overflow-y: auto; margin: 0; padding: 0; list-style: none; }
.product-directory-treeitem { min-width: 0; }

.product-directory-row {
  display: flex;
  min-width: 0;
  align-items: stretch;
  border-radius: 6px;
  padding-left: calc((var(--directory-depth) - 1) * 18px);
}

.product-directory-row:hover,
.product-directory-treeitem.is-selected > .product-directory-row {
  background: var(--pd-filter-highlighted-surface, #f3f6fa);
}

.product-directory-treeitem.is-selected > .product-directory-row {
  background: var(--pd-filter-selected-surface, #eef4ff);
  color: var(--pd-filter-selected-text, #246bfe);
}

.product-directory-expand,
.product-directory-expand-placeholder {
  flex: 0 0 30px;
  width: 30px;
  min-height: 42px;
}

.product-directory-expand {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 5px;
  background: transparent;
  padding: 0;
  color: #64748b;
  cursor: pointer;
}

.product-directory-expand:hover,
.product-directory-expand:focus-visible {
  background: #e8edf4;
  color: #246bfe;
  outline: 0;
}

.product-directory-expand[aria-expanded="true"] > svg { transform: rotate(90deg); }

.product-directory-select {
  display: flex;
  min-width: 0;
  min-height: 42px;
  flex: 1 1 auto;
  align-items: center;
  justify-content: flex-start;
  gap: 10px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  padding: 4px 8px 4px 2px;
  color: inherit;
  cursor: pointer;
  font: inherit;
  text-align: left;
}

.product-directory-select.is-product {
  min-height: var(--product-directory-product-row-height);
}

.product-directory-select.is-unavailable {
  color: #94a3b8;
  cursor: not-allowed;
}

.product-directory-select:focus-visible {
  outline: 2px solid var(--pd-filter-focus-outline, rgb(36 107 254 / 35%));
  outline-offset: -2px;
}

.product-directory-select > svg { flex: 0 0 auto; margin-left: auto; color: #246bfe; }
.product-directory-thumbnail {
  display: grid;
  width: var(--product-directory-thumbnail-size);
  height: var(--product-directory-thumbnail-size);
  flex: 0 0 var(--product-directory-thumbnail-size);
  place-items: center;
  overflow: hidden;
  border: 1px solid #d8e0ea;
  border-radius: 5px;
  background: #f8fafc;
  color: #94a3b8;
}
.product-directory-thumbnail img { width: 100%; height: 100%; object-fit: contain; }
.product-directory-node-copy { display: flex; min-width: 0; flex: 1 1 auto; flex-direction: column; gap: 1px; }
.product-directory-node-copy strong { overflow: hidden; font-size: 13px; font-weight: 650; line-height: 18px; text-overflow: ellipsis; white-space: nowrap; }
.product-directory-node-copy small { overflow: hidden; color: #7b8798; font-size: 11px; line-height: 15px; text-overflow: ellipsis; white-space: nowrap; }

.product-directory-node-state,
.product-directory-state {
  display: flex;
  min-height: 36px;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 10px 6px 40px;
  color: #64748b;
  font-size: 11px;
}

.product-directory-state { padding-left: 10px; }
.product-directory-node-state.is-error,
.product-directory-state.is-error { color: #9f2936; }
.product-directory-node-state button,
.product-directory-state button { min-height: 28px; border: 1px solid #e9b8be; border-radius: 4px; background: #ffffff; padding: 0 8px; color: #8f2632; cursor: pointer; }
</style>
