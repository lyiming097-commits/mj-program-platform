<script setup>
import { computed, nextTick, ref, watch } from "vue";
import { ChevronDown, ChevronRight, Eye, GitBranch, LoaderCircle, Search } from "@lucide/vue";

const props = defineProps({
  nodes: { type: Array, default: () => [] },
  focusedNodeId: { type: String, default: "" },
  loading: { type: Boolean, default: false },
});
const emit = defineEmits(["locate", "focus"]);

const keyword = ref("");
const expandedNodeIds = ref(new Set());
const scrollContainer = ref(null);
let activeNodeId = "";
let knownBranchIds = new Set();

const nodeById = computed(() => new Map(props.nodes.map(node => [String(node.clientId || ""), node])));
const childrenByParent = computed(() => {
  const result = new Map();
  props.nodes.forEach(node => {
    const parentId = String(node.parentClientId || "");
    if (!result.has(parentId)) result.set(parentId, []);
    result.get(parentId).push(node);
  });
  result.forEach(rows => rows.sort((left, right) => Number(left.sortOrder || 0) - Number(right.sortOrder || 0)));
  return result;
});
const navigationNodeIds = computed(() => new Set(
  props.nodes
    .filter(node => node.nodeType === "component" || Boolean(childrenByParent.value.get(node.clientId)?.length))
    .map(node => node.clientId),
));
const navigationNodes = computed(() => props.nodes.filter(node => navigationNodeIds.value.has(node.clientId)));
const navigationChildrenByParent = computed(() => {
  const result = new Map();
  navigationNodes.value.forEach(node => {
    const parentId = navigationNodeIds.value.has(node.parentClientId) ? node.parentClientId : "";
    if (!result.has(parentId)) result.set(parentId, []);
    result.get(parentId).push(node);
  });
  result.forEach(rows => rows.sort((left, right) => Number(left.sortOrder || 0) - Number(right.sortOrder || 0)));
  return result;
});
const branchNodeIds = computed(() => navigationNodes.value
  .filter(node => Boolean(navigationChildrenByParent.value.get(node.clientId)?.length))
  .map(node => node.clientId));
const searchVisibleIds = computed(() => {
  const normalized = normalizeKeyword(keyword.value);
  if (!normalized) return null;
  const visible = new Set();
  navigationNodes.value.forEach(node => {
    const matched = [node.materialName, node.materialCode, node.drawingNumber, node.materialSpec]
      .some(value => normalizeKeyword(value).includes(normalized));
    if (!matched) return;
    let current = node;
    const visited = new Set();
    while (current && !visited.has(current.clientId)) {
      visited.add(current.clientId);
      if (navigationNodeIds.value.has(current.clientId)) visible.add(current.clientId);
      current = nodeById.value.get(String(current.parentClientId || ""));
    }
  });
  return visible;
});
const navigationRows = computed(() => {
  const result = [];
  const allRoots = navigationChildrenByParent.value.get("") || [];
  const roots = searchVisibleIds.value
    ? allRoots.filter(node => searchVisibleIds.value.has(node.clientId))
    : allRoots;
  const stack = roots.map((node, index) => ({
    node,
    depth: 0,
    isLastSibling: index === roots.length - 1,
    ancestorContinuations: [],
  })).reverse();
  while (stack.length) {
    const { node, depth, isLastSibling, ancestorContinuations } = stack.pop();
    if (searchVisibleIds.value && !searchVisibleIds.value.has(node.clientId)) continue;
    const allChildren = navigationChildrenByParent.value.get(node.clientId) || [];
    const visibleChildren = searchVisibleIds.value
      ? allChildren.filter(child => searchVisibleIds.value.has(child.clientId))
      : allChildren;
    const hasChildren = Boolean(visibleChildren.length);
    const canFocus = Boolean(childrenByParent.value.get(node.clientId)?.length);
    result.push({ ...node, depth, hasChildren, canFocus, isLastSibling, ancestorContinuations });
    if (hasChildren && (searchVisibleIds.value || expandedNodeIds.value.has(node.clientId))) {
      for (let index = visibleChildren.length - 1; index >= 0; index -= 1) {
        stack.push({
          node: visibleChildren[index],
          depth: depth + 1,
          isLastSibling: index === visibleChildren.length - 1,
          ancestorContinuations: [...ancestorContinuations, !isLastSibling],
        });
      }
    }
  }
  return result;
});

watch(() => branchNodeIds.value.join("|"), () => {
  const nextBranchIds = new Set(branchNodeIds.value);
  const nextExpanded = new Set([...expandedNodeIds.value].filter(clientId => nextBranchIds.has(clientId)));
  nextBranchIds.forEach(clientId => {
    if (!knownBranchIds.has(clientId)) nextExpanded.add(clientId);
  });
  knownBranchIds = nextBranchIds;
  expandedNodeIds.value = nextExpanded;
}, { immediate: true });

watch(navigationRows, () => nextTick(applyActiveClass), { flush: "post" });
watch(() => props.focusedNodeId, () => nextTick(applyActiveClass), { flush: "post" });

function normalizeKeyword(value) {
  return String(value || "").trim().toLowerCase();
}

function nodeLabel(node) {
  return String(node?.materialName || node?.drawingNumber || node?.materialCode || "未命名节点");
}

function nodeCode(node) {
  return String(node?.drawingNumber || node?.materialCode || "");
}

function toggleExpanded(clientId) {
  const next = new Set(expandedNodeIds.value);
  if (next.has(clientId)) next.delete(clientId);
  else next.add(clientId);
  expandedNodeIds.value = next;
}

function applyActiveClass() {
  const container = scrollContainer.value;
  if (!container) return;
  container.querySelector(".bom-nav-row.is-active")?.classList.remove("is-active");
  if (!activeNodeId) return;
  container.querySelector(`[data-bom-nav-id="${CSS.escape(activeNodeId)}"]`)?.classList.add("is-active");
}

function setActiveNode(clientId) {
  let currentId = clientId;
  const visited = new Set();
  while (currentId && !visited.has(currentId) && !navigationNodeIds.value.has(currentId)) {
    visited.add(currentId);
    currentId = String(nodeById.value.get(currentId)?.parentClientId || "");
  }
  activeNodeId = navigationNodeIds.value.has(currentId) ? currentId : "";
  applyActiveClass();
}

defineExpose({ setActiveNode });
</script>

<template>
  <div class="bom-structure-sidebar flex min-h-0 flex-1 flex-col bg-white">
    <div class="shrink-0 border-b border-slate-100 p-3">
      <label class="flex h-9 items-center gap-2 rounded-md border border-slate-200 bg-white px-3 focus-within:border-blue-300 focus-within:ring-2 focus-within:ring-blue-100">
        <Search class="h-4 w-4 shrink-0 text-slate-400" />
        <input v-model.trim="keyword" type="search" class="min-w-0 flex-1 border-0 bg-transparent text-sm outline-none placeholder:text-slate-300" placeholder="搜索组件、物料或图号" />
      </label>
      <div class="mt-2 flex items-center justify-between text-[11px] font-semibold text-slate-400">
        <span>结构节点 {{ navigationNodes.length }}</span>
        <span v-if="keyword">匹配 {{ navigationRows.length }}</span>
      </div>
    </div>

    <div v-if="loading && !nodes.length" class="flex min-h-0 flex-1 items-center justify-center gap-2 text-sm text-slate-400">
      <LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />正在加载
    </div>
    <div v-else ref="scrollContainer" class="min-h-0 flex-1 overflow-auto px-2 py-2" style="scrollbar-width: thin">
      <div
        v-for="node in navigationRows"
        :key="node.clientId"
        class="bom-nav-row group mb-0.5 flex h-10 min-w-0 items-center rounded-md border border-transparent text-slate-600 hover:border-slate-200 hover:bg-slate-50"
        :class="{ 'is-focused': focusedNodeId === node.clientId }"
        :data-bom-nav-id="node.clientId"
        :data-bom-nav-depth="node.depth"
      >
        <span v-for="(continues, index) in node.ancestorContinuations" :key="index" class="bom-nav-guide" :class="{ 'is-continuing': continues }" aria-hidden="true"></span>
        <span class="bom-nav-branch" :class="{ 'is-last': node.isLastSibling, 'is-root': node.depth === 0 }" aria-hidden="true"></span>
        <button v-if="node.hasChildren" type="button" class="bom-nav-toggle" :title="expandedNodeIds.has(node.clientId) ? '收起' : '展开'" @click.stop="toggleExpanded(node.clientId)">
          <ChevronDown v-if="searchVisibleIds || expandedNodeIds.has(node.clientId)" class="h-3.5 w-3.5" />
          <ChevronRight v-else class="h-3.5 w-3.5" />
        </button>
        <span v-else class="bom-nav-dot" aria-hidden="true"></span>
        <button type="button" class="flex h-full min-w-0 flex-1 items-center gap-2 text-left" :title="nodeLabel(node)" data-bom-nav-locate @click="emit('locate', node.clientId)">
          <GitBranch class="h-3.5 w-3.5 shrink-0" :class="node.nodeType === 'component' ? 'text-blue-500' : 'text-slate-400'" />
          <span class="min-w-0 flex-1">
            <span class="block truncate text-xs font-semibold">{{ nodeLabel(node) }}</span>
            <span v-if="nodeCode(node)" class="mt-0.5 block truncate font-mono text-[10px] text-slate-400">{{ nodeCode(node) }}</span>
          </span>
        </button>
        <button v-if="node.canFocus" type="button" class="bom-nav-focus" title="聚焦此组件" data-bom-nav-focus @click.stop="emit('focus', node.clientId)">
          <Eye class="h-3.5 w-3.5" />
        </button>
      </div>
      <div v-if="!navigationRows.length" class="py-12 text-center text-sm text-slate-400">
        {{ keyword ? '暂无匹配结构' : '当前 BOM 暂无组件结构' }}
      </div>
    </div>
  </div>
</template>

<style scoped>
.bom-structure-sidebar { contain: layout paint; }
.bom-nav-row {
  contain: layout paint style;
  content-visibility: auto;
  contain-intrinsic-size: 40px;
}
.bom-nav-row.is-active { border-color: #bfdbfe; background: #eff6ff; color: #1d4ed8; }
.bom-nav-row.is-focused { box-shadow: inset 3px 0 0 #2563eb; }
.bom-nav-guide,
.bom-nav-branch {
  position: relative;
  width: 14px;
  height: 100%;
  flex: 0 0 14px;
}
.bom-nav-guide.is-continuing::before,
.bom-nav-branch::before {
  position: absolute;
  top: -1px;
  bottom: -1px;
  left: 50%;
  width: 1px;
  background: #cbd5e1;
  content: "";
}
.bom-nav-branch::after {
  position: absolute;
  top: 50%;
  right: 0;
  left: 50%;
  height: 1px;
  background: #cbd5e1;
  content: "";
}
.bom-nav-branch.is-last::before { bottom: 50%; }
.bom-nav-branch.is-root::before { display: none; }
.bom-nav-toggle,
.bom-nav-focus {
  display: inline-flex;
  width: 24px;
  height: 24px;
  flex: 0 0 24px;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  color: #64748b;
}
.bom-nav-toggle:hover,
.bom-nav-focus:hover { background: #dbeafe; color: #1d4ed8; }
.bom-nav-focus { margin-right: 4px; opacity: 0; }
.bom-nav-row:hover .bom-nav-focus,
.bom-nav-row.is-focused .bom-nav-focus,
.bom-nav-focus:focus-visible { opacity: 1; }
.bom-nav-dot {
  width: 5px;
  height: 5px;
  margin: 0 9.5px;
  flex: 0 0 5px;
  border-radius: 1px;
  background: #94a3b8;
}
</style>
