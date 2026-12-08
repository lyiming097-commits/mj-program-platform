<script setup>
import { computed, ref, watch } from "vue";
import { ChevronRight, X } from "@lucide/vue";

const props = defineProps({
  nodes: { type: Array, default: () => [] },
  focusedNodeId: { type: String, default: "" },
});
const emit = defineEmits(["locate", "exit-focus"]);

const activeNodeId = ref("");
const nodeById = computed(() => new Map(props.nodes.map(node => [String(node.clientId || ""), node])));
const fallbackNode = computed(() => {
  if (props.focusedNodeId && nodeById.value.has(props.focusedNodeId)) return nodeById.value.get(props.focusedNodeId);
  return props.nodes.find(node => !node.parentClientId) || props.nodes[0] || null;
});
const activeNode = computed(() => nodeById.value.get(activeNodeId.value) || fallbackNode.value);
const focusedNode = computed(() => nodeById.value.get(props.focusedNodeId) || null);
const pathNodes = computed(() => {
  const result = [];
  let node = activeNode.value;
  const visited = new Set();
  while (node && !visited.has(node.clientId)) {
    visited.add(node.clientId);
    result.unshift(node);
    node = nodeById.value.get(String(node.parentClientId || ""));
  }
  return result;
});
const fullPathTitle = computed(() => pathNodes.value.map(nodeLabel).join(" > "));

watch(() => props.nodes.map(node => node.clientId).join("|"), () => {
  if (activeNodeId.value && !nodeById.value.has(activeNodeId.value)) activeNodeId.value = "";
});

function nodeLabel(node) {
  return String(node?.materialName || node?.drawingNumber || node?.materialCode || "未命名节点");
}

function setActiveNode(clientId) {
  activeNodeId.value = nodeById.value.has(clientId) ? clientId : "";
}

defineExpose({ setActiveNode });
</script>

<template>
  <div class="bom-current-path flex min-h-12 shrink-0 items-center gap-3 border-b border-slate-100 bg-slate-50/80 px-3 py-2">
    <div class="flex min-w-0 flex-1 items-start gap-2">
      <span class="shrink-0 pt-[7px] text-xs font-bold text-slate-500">当前</span>
      <nav class="bom-current-path-nav flex min-w-0 flex-1 flex-wrap items-center gap-x-1 gap-y-1" :title="fullPathTitle" aria-label="当前 BOM 路径">
        <span v-for="(node, index) in pathNodes" :key="node.clientId" class="bom-path-segment">
          <ChevronRight v-if="index" class="h-3.5 w-3.5 shrink-0 text-slate-300" />
          <button
            type="button"
            class="bom-path-bubble"
            :class="{ 'is-current': index === pathNodes.length - 1 }"
            :title="nodeLabel(node)"
            :aria-current="index === pathNodes.length - 1 ? 'location' : undefined"
            @click="emit('locate', node.clientId)"
          >
            {{ nodeLabel(node) }}
          </button>
        </span>
        <span v-if="!pathNodes.length" class="text-xs text-slate-400">暂无节点</span>
      </nav>
    </div>

    <div v-if="focusedNode" class="flex shrink-0 items-center gap-2">
      <span v-if="focusedNode" class="hidden max-w-[180px] truncate text-xs font-semibold text-blue-700 xl:inline" :title="nodeLabel(focusedNode)">
        聚焦：{{ nodeLabel(focusedNode) }}
      </span>
      <button v-if="focusedNode" type="button" class="bom-path-action" title="退出聚焦，恢复完整 BOM" @click="emit('exit-focus')">
        <X class="h-3.5 w-3.5" />退出聚焦
      </button>
    </div>
  </div>
</template>

<style scoped>
.bom-path-segment {
  display: inline-flex;
  min-width: 0;
  max-width: 100%;
  align-items: center;
  gap: 4px;
}
.bom-path-bubble {
  display: inline-flex;
  min-height: 26px;
  min-width: 0;
  max-width: min(320px, 100%);
  flex: 0 1 auto;
  align-items: center;
  border: 1px solid #dbe4ef;
  border-radius: 6px;
  background: #f8fafc;
  padding: 4px 9px;
  color: #475569;
  font-size: 12px;
  font-weight: 700;
  line-height: 16px;
  overflow-wrap: anywhere;
  text-align: left;
  white-space: normal;
  transition: border-color 120ms ease, background-color 120ms ease, color 120ms ease;
}
.bom-path-bubble:hover {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #1d4ed8;
}
.bom-path-bubble:focus-visible {
  border-color: #60a5fa;
  outline: 2px solid #bfdbfe;
  outline-offset: 1px;
}
.bom-path-bubble.is-current {
  border-color: #93c5fd;
  background: #eff6ff;
  color: #1d4ed8;
}
.bom-path-action {
  display: inline-flex;
  height: 28px;
  align-items: center;
  gap: 5px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  background: #fff;
  padding: 0 9px;
  color: #475569;
  font-size: 12px;
  font-weight: 700;
  white-space: nowrap;
}
.bom-path-action:hover { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; }
</style>
