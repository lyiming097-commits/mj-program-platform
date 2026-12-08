<script setup>
import { computed, nextTick, reactive, ref, watch } from "vue";
import CustomProductTreesWorkspace from "./CustomProductTreesWorkspace.vue";
import SoftwareDefectCustomTreesWorkspace from "./SoftwareDefectCustomTreesWorkspace.vue";
import { listCustomProductTrees, reorderCustomProductTreeList, toErrorMessage } from "@/api/dev-management";

const props = defineProps({
  active: Boolean,
  canManage: Boolean,
  identity: { type: String, default: "" },
  trees: { type: Array, default: () => [] },
});
const emit = defineEmits(["detail", "summary", "refreshed", "changed", "notify"]);
const workspace = ref(null);
const treeId = ref(null);
const productType = ref("hardware");
const mounted = ref(false);
const epoch = ref(0);
const preparing = ref(false);
const uiState = reactive({ expanded: {}, selected: {}, viewports: {} });
const Workspace = computed(() => productType.value === "software" ? SoftwareDefectCustomTreesWorkspace : CustomProductTreesWorkspace);
const eligible = computed(() => props.active && props.canManage);

watch(() => [props.identity, eligible.value], () => {
  epoch.value++;
  mounted.value = false;
  preparing.value = false;
}, { flush: "sync" });

async function run(payload) {
  if (!eligible.value || preparing.value || workspace.value?.isBusy?.()) return;
  const currentEpoch = epoch.value;
  preparing.value = true;
  try {
    if (!payload.nodeId && ["move-up", "move-down"].includes(payload.actionId)) {
      const latest = await listCustomProductTrees({ includeInactive: true });
      if (!eligible.value || currentEpoch !== epoch.value) return;
      const index = latest.findIndex(tree => Number(tree.id) === Number(payload.treeId));
      const target = index + (payload.actionId === "move-up" ? -1 : 1);
      if (index < 0 || target < 0 || target >= latest.length) throw new Error("目录树顺序已变化，请刷新后重试");
      const ids = latest.map(tree => tree.id);
      const reordered = [...ids];
      [reordered[index], reordered[target]] = [reordered[target], reordered[index]];
      const saved = await reorderCustomProductTreeList(reordered, ids);
      if (!eligible.value || currentEpoch !== epoch.value) return;
      saved.forEach(({ nodes, ...tree }) => emit("summary", tree));
      emit("changed", { treeId: payload.treeId });
      emit("notify", "产品目录树顺序已保存");
      payload.trigger?.focus?.();
      return;
    }
    treeId.value = payload.treeId || null;
    productType.value = props.trees.find(tree => Number(tree.id) === Number(treeId.value))?.productType || "hardware";
    mounted.value = true;
    await nextTick();
    if (!eligible.value || currentEpoch !== epoch.value) return;
    await workspace.value.runMaintenanceAction(payload);
  } catch (error) {
    if (!eligible.value || currentEpoch !== epoch.value) return;
    if (!payload.nodeId && ["move-up", "move-down"].includes(payload.actionId) && Number(error?.status) === 409) {
      try {
        const latest = await listCustomProductTrees({ includeInactive: true });
        if (!eligible.value || currentEpoch !== epoch.value) return;
        emit("refreshed", latest);
      } catch {
        if (eligible.value && currentEpoch === epoch.value) emit("notify", "产品树顺序冲突，重新读取失败，请刷新后重试");
        return;
      }
    }
    emit("notify", toErrorMessage(error, "产品树维护失败"));
  } finally {
    if (currentEpoch === epoch.value) {
      preparing.value = false;
      if (["move-up", "move-down", "toggle-tree", "toggle-node"].includes(payload.actionId)) {
        await nextTick();
        if (eligible.value && payload.trigger?.isConnected) payload.trigger.focus({ preventScroll: true });
      }
    }
  }
}

defineExpose({
  run,
  hasPendingChanges: () => Boolean(preparing.value || workspace.value?.hasPendingChanges?.()),
  isBusy: () => Boolean(preparing.value || workspace.value?.isBusy?.()),
  requestLeave: action => preparing.value || workspace.value?.isBusy?.() ? true : workspace.value?.requestLeave?.(action) || false,
});
</script>

<template>
  <component v-if="mounted && eligible" :is="Workspace" :key="`${epoch}:${productType}`" ref="workspace"
    maintenance-only :active="active" :can-manage="canManage" :tree-id="treeId"
    :draft-identity="identity" :ui-state="uiState"
    @tree-detail-updated="tree => emit('detail', tree)" @tree-updated="tree => emit('summary', tree)"
    @catalog-changed="event => emit('changed', event)" @notify="message => emit('notify', message)" />
</template>
