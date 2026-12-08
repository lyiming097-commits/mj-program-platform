<script setup>
import { computed, nextTick, onActivated, onBeforeUnmount, onDeactivated, ref, watch } from "vue";
import { Ban, FolderPlus, GripVertical, Network, Pencil, RotateCcw, Trash2 } from "@lucide/vue";

import {
  createCustomProductTree,
  deleteCustomProductTree,
  getCanvasPreference,
  getGeneralConfiguration,
  listCustomProductTrees,
  reorderCustomProductTreeList,
  setCustomProductTreeActive,
  toErrorMessage,
  updateCanvasPreference,
  updateCustomProductTree,
  updateGeneralConfiguration,
} from "@/api/dev-management";
import DevManagementLoadingState from "@/components/DevManagementLoadingState.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import CustomProductTreeDialog from "@/components/product-development/CustomProductTreeDialog.vue";
import { customProductTreeTypeLabel } from "@/data/custom-product-tree-type";
import {
  applyCanvasAppearance,
  grayHex,
  normalizeCanvasAppearance,
} from "@/data/canvas-appearance";
import { useDevManagementNotifications } from "@/data/useDevManagementNotifications";
import {
  normalizeRetentionConfig,
  retentionRiskMessage,
  validateRetentionConfig,
} from "./general-settings";
import { reorderCustomProductTrees } from "./tree-order";

const props = defineProps({
  active: { type: Boolean, default: true },
  canManageConfiguration: { type: Boolean, default: false },
  canManageCustomProductTrees: { type: Boolean, default: false },
});
const emit = defineEmits(["appearance-change", "confirm-open-change", "open-custom-tree", "open-product-catalog", "custom-tree-created"]);
const { notify } = useDevManagementNotifications();

const loading = ref(true);
const appearanceLoaded = ref(false);
const retentionLoaded = ref(false);
const savingAppearance = ref(false);
const savingRetention = ref(false);
const error = ref("");
const retentionRevision = ref("");
const appearanceRevision = ref("");
const savedRetention = ref(normalizeRetentionConfig());
const draftRetention = ref(normalizeRetentionConfig());
const savedAppearance = ref(normalizeCanvasAppearance());
const draftAppearance = ref(normalizeCanvasAppearance());
const riskWarningOpen = ref(false);
const customTreeCreateOpen = ref(false);
const customTreeCreateSaving = ref(false);
const customTreeCreateError = ref("");
const customTreeCreateDialogRef = ref(null);
const customTreeSelected = ref(null);
const customTrees = ref([]);
const customTreesLoaded = ref(false);
const customTreesLoading = ref(false);
const customTreesError = ref("");
const customTreeActionError = ref("");
const customTreeDeleteSaving = ref(false);
const customTreeActiveSaving = ref(false);
const customTreeOrderSaving = ref(false);
const customTreeOrderAnnouncement = ref("");
const draggedCustomTreeId = ref(null);
const customTreeDropTarget = ref(null);
const pendingDeleteTree = ref(null);
const pendingActiveTree = ref(null);
let loadGeneration = 0;
let customTreeLoadGeneration = 0;
let persistTimer = null;

const saving = computed(() => savingAppearance.value || savingRetention.value);
const customTreeOperationsLocked = computed(() => (
  customTreeCreateSaving.value || customTreeDeleteSaving.value || customTreeOrderSaving.value
  || customTreeActiveSaving.value || Boolean(pendingActiveTree.value) || Boolean(pendingDeleteTree.value)
));
const loaded = computed(() => (
  appearanceLoaded.value
  && (!props.canManageConfiguration || retentionLoaded.value)
));
const hasLoadedContent = computed(() => appearanceLoaded.value || retentionLoaded.value);
const retentionChanged = computed(() => (
  savedRetention.value.enabled !== draftRetention.value.enabled
  || Number(savedRetention.value.retainedVersionCount) !== Number(draftRetention.value.retainedVersionCount)
));
const appearanceChanged = computed(() => (
  Number(savedAppearance.value.backgroundGray) !== Number(draftAppearance.value.backgroundGray)
  || savedAppearance.value.showGrid !== draftAppearance.value.showGrid
));
const validationError = computed(() => validateRetentionConfig(draftRetention.value));
const riskMessage = retentionRiskMessage();
const appearanceHex = computed(() => grayHex(draftAppearance.value.backgroundGray));
const appearancePreviewStyle = computed(() => ({ backgroundColor: appearanceHex.value }));

function applyRetentionConfiguration(data) {
  retentionRevision.value = String(data?.revision || retentionRevision.value || "");
  const normalized = normalizeRetentionConfig(data);
  savedRetention.value = normalized;
  draftRetention.value = { ...normalized };
  retentionLoaded.value = true;
}

function applyAppearanceConfiguration(data) {
  appearanceRevision.value = String(data?.revision || appearanceRevision.value || "");
  const normalized = normalizeCanvasAppearance(data);
  savedAppearance.value = normalized;
  draftAppearance.value = { ...normalized };
  appearanceLoaded.value = true;
  applyCanvasAppearance(normalized);
  emit("appearance-change", normalized);
}

async function loadData({ preserve = hasLoadedContent.value } = {}) {
  const generation = ++loadGeneration;
  loading.value = true;
  error.value = "";
  const requests = [getCanvasPreference()];
  if (props.canManageConfiguration) requests.push(getGeneralConfiguration());
  const results = await Promise.allSettled(requests);
  if (generation !== loadGeneration) return;

  const failures = [];
  if (results[0].status === "fulfilled") {
    applyAppearanceConfiguration(results[0].value);
  } else {
    failures.push(toErrorMessage(results[0].reason, "画板外观加载失败"));
    if (!preserve) appearanceLoaded.value = false;
  }
  if (props.canManageConfiguration) {
    if (results[1].status === "fulfilled") {
      applyRetentionConfiguration(results[1].value);
    } else {
      failures.push(toErrorMessage(results[1].reason, "附件保留配置加载失败"));
      if (!preserve) retentionLoaded.value = false;
    }
  } else {
    retentionLoaded.value = false;
  }
  error.value = failures.join("；");
  loading.value = false;
}

function normalizedRetentionDraft() {
  return {
    enabled: draftRetention.value.enabled === true,
    retainedVersionCount: Number(draftRetention.value.retainedVersionCount),
  };
}

async function persistRetentionConfiguration() {
  window.clearTimeout(persistTimer);
  persistTimer = null;
  if (savingRetention.value || validationError.value || !retentionChanged.value) return;
  const previous = { ...savedRetention.value };
  savingRetention.value = true;
  error.value = "";
  try {
    const data = await updateGeneralConfiguration({
      revision: retentionRevision.value,
      versionAttachmentRetention: normalizedRetentionDraft(),
    });
    applyRetentionConfiguration(data);
    notify("附件保留配置已更新");
  } catch (reason) {
    draftRetention.value = previous;
    if (reason?.code === "REVISION_CONFLICT") {
      try {
        applyRetentionConfiguration(await getGeneralConfiguration());
        error.value = "附件保留配置已被其他管理员更新，当前页面已恢复为服务器最新配置";
      } catch {
        error.value = `${toErrorMessage(reason, "附件保留配置更新失败")}，已恢复上次配置`;
      }
    } else {
      error.value = `${toErrorMessage(reason, "附件保留配置更新失败")}，已恢复上次配置`;
    }
    notify(error.value);
  } finally {
    savingRetention.value = false;
  }
}

async function persistAppearanceConfiguration() {
  if (savingAppearance.value || !appearanceChanged.value) return;
  const previous = { ...savedAppearance.value };
  savingAppearance.value = true;
  error.value = "";
  try {
    const data = await updateCanvasPreference({
      revision: appearanceRevision.value,
      canvasAppearance: normalizeCanvasAppearance(draftAppearance.value),
    });
    applyAppearanceConfiguration(data);
    notify("画板外观已更新");
  } catch (reason) {
    draftAppearance.value = previous;
    applyCanvasAppearance(previous);
    if (reason?.code === "REVISION_CONFLICT") {
      try {
        applyAppearanceConfiguration(await getCanvasPreference());
        error.value = "画板外观已在其他页面更新，当前页面已恢复为服务器最新配置";
      } catch {
        error.value = `${toErrorMessage(reason, "画板外观更新失败")}，已恢复上次配置`;
      }
    } else {
      error.value = `${toErrorMessage(reason, "画板外观更新失败")}，已恢复上次配置`;
    }
    notify(error.value);
  } finally {
    savingAppearance.value = false;
  }
}

function previewAppearance() {
  applyCanvasAppearance(draftAppearance.value);
}

function commitAppearanceChange() {
  previewAppearance();
  void persistAppearanceConfiguration();
}

function persistEnabledChange() {
  window.clearTimeout(persistTimer);
  persistTimer = null;
  if (validationError.value) {
    draftRetention.value = { ...savedRetention.value };
    notify(validationError.value);
    return;
  }
  if (draftRetention.value.enabled && !savedRetention.value.enabled) {
    riskWarningOpen.value = true;
    return;
  }
  void persistRetentionConfiguration();
}

function scheduleRetentionChange() {
  error.value = "";
  window.clearTimeout(persistTimer);
  persistTimer = null;
  if (validationError.value) return;
  persistTimer = window.setTimeout(() => {
    void persistRetentionConfiguration();
  }, 400);
}

function commitRetentionChange() {
  window.clearTimeout(persistTimer);
  persistTimer = null;
  if (validationError.value) {
    const message = `${validationError.value}，已恢复上次配置`;
    draftRetention.value = { ...savedRetention.value };
    notify(message);
    return;
  }
  void persistRetentionConfiguration();
}

function cancelRiskWarning() {
  riskWarningOpen.value = false;
  draftRetention.value.enabled = savedRetention.value.enabled;
}

function confirmRiskWarning() {
  riskWarningOpen.value = false;
  void persistRetentionConfiguration();
}

async function loadCustomTrees() {
  if (!props.canManageCustomProductTrees || customTreeOrderSaving.value) return;
  const generation = ++customTreeLoadGeneration;
  customTreesLoading.value = true;
  customTreesError.value = "";
  try {
    const trees = await listCustomProductTrees({ includeInactive: "true" });
    if (generation !== customTreeLoadGeneration) return;
    customTrees.value = trees;
    customTreesLoaded.value = true;
  } catch (requestError) {
    if (generation === customTreeLoadGeneration) {
      customTreesError.value = toErrorMessage(requestError, "产品目录树加载失败");
    }
  } finally {
    if (generation === customTreeLoadGeneration) customTreesLoading.value = false;
  }
}

function canReorderCustomTrees() {
  return props.canManageCustomProductTrees && customTreesLoaded.value
    && !customTreesLoading.value && !customTreeCreateOpen.value && !pendingDeleteTree.value && !pendingActiveTree.value
    && !customTreeCreateSaving.value && !customTreeDeleteSaving.value && !customTreeActiveSaving.value
    && !customTreeOrderSaving.value && customTrees.value.length > 1;
}

function clearCustomTreeDrag() {
  draggedCustomTreeId.value = null;
  customTreeDropTarget.value = null;
}

function startCustomTreeDrag(tree, event) {
  if (!canReorderCustomTrees()) {
    event.preventDefault();
    return;
  }
  draggedCustomTreeId.value = tree.id;
  customTreeDropTarget.value = null;
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", String(tree.id));
  }
}

function dragCustomTreeOver(tree, event) {
  if (!canReorderCustomTrees() || draggedCustomTreeId.value == null
    || draggedCustomTreeId.value === tree.id) {
    customTreeDropTarget.value = null;
    return;
  }
  event.preventDefault();
  if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
  const bounds = event.currentTarget.getBoundingClientRect();
  customTreeDropTarget.value = {
    id: tree.id,
    placement: event.clientY < bounds.top + bounds.height / 2 ? "before" : "after",
  };
}

async function applyCustomTreeOrder(tree, nextTrees, { restoreFocus = false } = {}) {
  if (!canReorderCustomTrees()) return;
  const previousTrees = [...customTrees.value];
  const expectedIds = previousTrees.map((item) => item.id);
  const treeIds = nextTrees.map((item) => item.id);
  if (expectedIds.every((id, index) => id === treeIds[index])) return;

  const newIndex = treeIds.indexOf(tree.id);
  customTreeActionError.value = "";
  customTreeOrderAnnouncement.value = `正在保存“${tree.name}”的新顺序`;
  customTreeOrderSaving.value = true;
  customTrees.value = nextTrees.map((item, index) => ({ ...item, sortOrder: index }));
  let orderConflict = false;
  try {
    customTrees.value = await reorderCustomProductTreeList(treeIds, expectedIds);
    customTreeOrderAnnouncement.value = `已将“${tree.name}”移动到第 ${newIndex + 1} 项`;
    notify("产品目录树顺序已保存");
  } catch (requestError) {
    customTrees.value = previousTrees;
    customTreeActionError.value = toErrorMessage(requestError, "产品目录树排序失败，已恢复原顺序");
    customTreeOrderAnnouncement.value = `“${tree.name}”排序失败`;
    orderConflict = requestError?.status === 409 || requestError?.code === "CUSTOM_PRODUCT_TREE_ORDER_CONFLICT";
    if (orderConflict) {
      customTreeOrderAnnouncement.value = "产品目录树顺序已变化，正在刷新列表";
    }
  } finally {
    customTreeOrderSaving.value = false;
  }
  if (orderConflict) await loadCustomTrees();
  if (restoreFocus && props.active) {
    await nextTick();
    document.querySelector(`[data-tree-order-id="${tree.id}"]`)?.focus();
  }
}

function dropCustomTree(tree, event) {
  if (draggedCustomTreeId.value == null || !canReorderCustomTrees()) {
    clearCustomTreeDrag();
    return;
  }
  event.preventDefault();
  const source = customTrees.value.find((item) => item.id === draggedCustomTreeId.value);
  const placement = customTreeDropTarget.value?.id === tree.id
    ? customTreeDropTarget.value.placement : "before";
  const nextTrees = reorderCustomProductTrees(customTrees.value, draggedCustomTreeId.value, tree.id, placement);
  clearCustomTreeDrag();
  if (source) void applyCustomTreeOrder(source, nextTrees);
}

function handleCustomTreeOrderKeydown(tree, event) {
  if (!["ArrowUp", "ArrowDown"].includes(event.key) || !canReorderCustomTrees()) return;
  event.preventDefault();
  const index = customTrees.value.findIndex((item) => item.id === tree.id);
  const target = customTrees.value[index + (event.key === "ArrowUp" ? -1 : 1)];
  if (!target) return;
  const nextTrees = reorderCustomProductTrees(
    customTrees.value, tree.id, target.id, event.key === "ArrowUp" ? "before" : "after",
  );
  void applyCustomTreeOrder(tree, nextTrees, { restoreFocus: true });
}

function openCustomTreeCreate() {
  if (!props.canManageCustomProductTrees || customTreeOperationsLocked.value) return;
  customTreeSelected.value = null;
  customTreeCreateError.value = "";
  customTreeCreateOpen.value = true;
}

function openCustomTreeEdit(tree) {
  if (!props.canManageCustomProductTrees || customTreeOperationsLocked.value) return;
  customTreeSelected.value = tree;
  customTreeCreateError.value = "";
  customTreeCreateOpen.value = true;
}

function closeCustomTreeCreate() {
  if (customTreeCreateSaving.value) return;
  customTreeCreateOpen.value = false;
  customTreeCreateError.value = "";
  customTreeSelected.value = null;
}

async function submitCustomTreeCreate(values) {
  if (!props.canManageCustomProductTrees || customTreeCreateSaving.value) return;
  customTreeCreateSaving.value = true;
  customTreeCreateError.value = "";
  try {
    const tree = customTreeSelected.value;
    const savedTree = tree
      ? await updateCustomProductTree(tree.id, values)
      : await createCustomProductTree(values);
    emit("custom-tree-created", savedTree);
    await loadCustomTrees();
    customTreeCreateOpen.value = false;
    customTreeSelected.value = null;
    customTreeActionError.value = "";
    notify(tree ? "产品目录树已更新" : "产品目录树已创建");
  } catch (requestError) {
    customTreeCreateError.value = toErrorMessage(requestError, customTreeSelected.value ? "产品目录树更新失败" : "产品目录树创建失败");
  } finally {
    customTreeCreateSaving.value = false;
  }
}

function requestCustomTreeDelete(tree) {
  if (!props.canManageCustomProductTrees || customTreeOperationsLocked.value) return;
  customTreeActionError.value = "";
  pendingDeleteTree.value = tree;
}

function cancelCustomTreeDelete() {
  if (customTreeDeleteSaving.value) return;
  const treeId = pendingDeleteTree.value?.id;
  pendingDeleteTree.value = null;
  if (treeId != null && props.active) void restoreCustomTreeActionFocus(`[data-tree-delete-id="${treeId}"]`);
}

function requestCustomTreeDeactivate(tree) {
  if (!props.canManageCustomProductTrees || !tree.active || customTreeOperationsLocked.value) return;
  customTreeActionError.value = "";
  pendingActiveTree.value = tree;
}

function cancelCustomTreeDeactivate() {
  if (customTreeActiveSaving.value) return;
  const treeId = pendingActiveTree.value?.id;
  pendingActiveTree.value = null;
  if (treeId != null && props.active) void restoreCustomTreeActiveFocus(treeId);
}

async function restoreCustomTreeActiveFocus(treeId) {
  await restoreCustomTreeActionFocus(`[data-tree-active-id="${treeId}"]`);
}

async function restoreCustomTreeActionFocus(selector) {
  await nextTick();
  document.querySelector(selector)?.focus();
}

async function changeCustomTreeActive(tree, active) {
  if (!tree || !props.canManageCustomProductTrees || customTreeCreateSaving.value
    || customTreeDeleteSaving.value || customTreeActiveSaving.value || customTreeOrderSaving.value
    || (active && pendingActiveTree.value) || (!active && pendingActiveTree.value?.id !== tree.id)) return;
  customTreeActiveSaving.value = true;
  customTreeActionError.value = "";
  let changed = false;
  try {
    const updated = await setCustomProductTreeActive(tree.id, active);
    changed = true;
    customTrees.value = customTrees.value.map((item) => item.id === tree.id ? updated : item);
    pendingActiveTree.value = null;
    notify(active ? "产品目录树已恢复" : "产品目录树已停用");
    await loadCustomTrees();
  } catch (requestError) {
    customTreeActionError.value = toErrorMessage(requestError, active ? "产品目录树恢复失败" : "产品目录树停用失败");
  } finally {
    customTreeActiveSaving.value = false;
  }
  if (changed && !active && props.active) await restoreCustomTreeActiveFocus(tree.id);
}

async function confirmCustomTreeDelete() {
  const tree = pendingDeleteTree.value;
  if (!tree || !props.canManageCustomProductTrees || customTreeDeleteSaving.value) return;
  customTreeDeleteSaving.value = true;
  customTreeActionError.value = "";
  let deleted = false;
  try {
    await deleteCustomProductTree(tree.id);
    deleted = true;
    customTrees.value = customTrees.value.filter((item) => item.id !== tree.id);
    notify("产品目录树已删除");
    await loadCustomTrees();
  } catch (requestError) {
    customTreeActionError.value = requestError?.code === "CUSTOM_PRODUCT_TREE_REFERENCED"
      ? `${toErrorMessage(requestError, "产品目录树已有业务引用，无法删除")}。请通过“管理节点”停用目录树。`
      : toErrorMessage(requestError, "产品目录树删除失败");
  } finally {
    customTreeDeleteSaving.value = false;
    pendingDeleteTree.value = null;
  }
  if (props.active) await restoreCustomTreeActionFocus(
    deleted ? '.general-card-action:not([disabled])' : `[data-tree-delete-id="${tree.id}"]`,
  );
}

function openCustomTreeNodes(tree) {
  if (!props.canManageCustomProductTrees || customTreeOperationsLocked.value) return;
  emit("open-custom-tree", tree);
}

function openProductCatalog() {
  if (!props.canManageCustomProductTrees || customTreeOperationsLocked.value) return;
  emit("open-product-catalog");
}

function hasPendingChanges() {
  return Boolean(customTreeCreateSaving.value || customTreeDeleteSaving.value || customTreeActiveSaving.value
    || customTreeOrderSaving.value || pendingActiveTree.value || pendingDeleteTree.value
    || customTreeCreateDialogRef.value?.hasPendingChanges?.());
}

function requestLeave(action) {
  if (!hasPendingChanges()) return false;
  if (customTreeCreateSaving.value || customTreeDeleteSaving.value || customTreeActiveSaving.value
    || customTreeOrderSaving.value || pendingActiveTree.value || pendingDeleteTree.value) return false;
  return customTreeCreateDialogRef.value?.requestLeave?.(action) ?? false;
}

watch([riskWarningOpen, pendingDeleteTree, pendingActiveTree], ([riskOpen, tree, activeTree]) => {
  emit("confirm-open-change", riskOpen || Boolean(tree) || Boolean(activeTree));
}, { immediate: true });
watch(() => props.active, (active) => {
  if (!active) {
    cancelRiskWarning();
    clearCustomTreeDrag();
    return;
  }
  if (!loaded.value) loadData({ preserve: false });
  if (props.canManageCustomProductTrees && !customTreesLoaded.value && !customTreesLoading.value) void loadCustomTrees();
}, { immediate: true });

onActivated(() => {
  if (hasLoadedContent.value && !loading.value && !saving.value) loadData({ preserve: true });
  if (props.canManageCustomProductTrees && !customTreesLoading.value && !customTreeOrderSaving.value && customTreesLoaded.value) void loadCustomTrees();
});

onDeactivated(() => {
  clearCustomTreeDrag();
  cancelRiskWarning();
  cancelCustomTreeDelete();
  cancelCustomTreeDeactivate();
  if (!hasPendingChanges()) closeCustomTreeCreate();
});

onBeforeUnmount(() => {
  clearCustomTreeDrag();
  window.clearTimeout(persistTimer);
  loadGeneration += 1;
  customTreeLoadGeneration += 1;
  emit("confirm-open-change", false);
});

defineExpose({ hasPendingChanges, requestLeave });
</script>

<template>
  <div class="general-settings" :aria-busy="loading || saving || customTreeCreateSaving || customTreesLoading || customTreeDeleteSaving || customTreeActiveSaving || customTreeOrderSaving" :inert="Boolean(pendingDeleteTree || pendingActiveTree) || undefined">
    <span v-if="hasLoadedContent && loading" class="sr-only" role="status" aria-live="polite">通用设置更新中</span>
    <header class="general-settings__header">
      <h1>通用</h1>
      <span v-if="hasLoadedContent" class="general-save-status" role="status" aria-live="polite">
        {{ saving ? "正在更新..." : "修改后自动保存" }}
      </span>
    </header>

    <DevManagementLoadingState v-if="!hasLoadedContent" :active="loading" label="正在加载通用设置..." />

    <div v-if="error" class="general-alert" role="alert">
      <span>{{ error }}</span>
      <button type="button" class="general-link-button" @click="loadData({ preserve: hasLoadedContent })">
        <RotateCcw :size="14" />重试
      </button>
    </div>

    <div v-if="hasLoadedContent || (!loading && canManageCustomProductTrees)" class="general-settings__content">
      <section v-if="canManageCustomProductTrees" class="general-card" aria-labelledby="custom-product-tree-heading">
        <div class="general-card__heading">
          <h2 id="custom-product-tree-heading">产品目录树</h2>
          <button
            type="button"
            class="general-card-action"
            aria-haspopup="dialog"
            :disabled="customTreeOperationsLocked"
            @click="openCustomTreeCreate"
          >
            <FolderPlus :size="16" aria-hidden="true" />
            新建产品目录树
          </button>
        </div>
        <div v-if="customTreesError" class="general-tree-message general-tree-message--error" role="alert">
          <span>{{ customTreesError }}</span>
          <button type="button" class="general-link-button" :disabled="customTreesLoading" @click="loadCustomTrees">
            <RotateCcw :size="14" aria-hidden="true" />重试
          </button>
        </div>
        <p v-if="customTreeActionError" class="general-tree-message general-tree-message--error" role="alert">{{ customTreeActionError }}</p>
        <span class="sr-only" role="status" aria-live="polite">{{ customTreeOrderAnnouncement }}</span>
        <p v-if="customTreesLoading && !customTreesLoaded" class="general-tree-message" role="status">正在加载产品目录树...</p>
        <p v-else-if="customTreesLoaded && !customTrees.length && !customTreesError" class="general-tree-message">暂无自建产品目录树</p>
        <div class="general-tree-list">
          <table class="general-tree-table">
            <caption class="sr-only">产品目录树列表</caption>
            <thead>
              <tr>
                <th scope="col">名称</th>
                <th scope="col">说明</th>
                <th scope="col">类型</th>
                <th scope="col" aria-sort="ascending">排序值</th>
                <th scope="col">状态</th>
                <th scope="col">节点数</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr class="general-tree-table__archive">
                <td data-label="名称" class="general-tree-table__name"><div class="general-tree-table__name-content"><span class="general-tree-drag-placeholder" aria-hidden="true"></span><span>产品档案</span></div></td>
                <td data-label="说明" class="general-tree-table__description">来自产品档案</td>
                <td data-label="类型"><span class="general-tree-type">硬件</span></td>
                <td data-label="排序值">固定</td>
                <td data-label="状态"><span class="general-tree-status">已启用</span></td>
                <td data-label="节点数">未统计</td>
                <td data-label="操作">
                  <div class="general-tree-actions">
                    <button type="button" class="general-tree-action" :disabled="customTreeOperationsLocked" data-ai-action="product-catalog.open" @click="openProductCatalog"><Network :size="14" aria-hidden="true" />查看目录</button>
                  </div>
                </td>
              </tr>
              <tr
                v-for="tree in customTrees" :key="tree.id"
                :class="{
                  'is-tree-dragging': draggedCustomTreeId === tree.id,
                  'is-drop-before': customTreeDropTarget?.id === tree.id && customTreeDropTarget.placement === 'before',
                  'is-drop-after': customTreeDropTarget?.id === tree.id && customTreeDropTarget.placement === 'after',
                }"
                @dragover="dragCustomTreeOver(tree, $event)"
                @drop="dropCustomTree(tree, $event)"
              >
                <td data-label="名称" class="general-tree-table__name"><div class="general-tree-table__name-content">
                  <button
                    type="button" class="general-tree-drag-handle" :draggable="canReorderCustomTrees()"
                    :disabled="!canReorderCustomTrees()" :data-tree-order-id="tree.id"
                    :title="`拖拽调整“${tree.name}”的顺序；也可使用方向键`"
                    :aria-label="`调整目录树顺序：${tree.name}，当前第 ${customTrees.indexOf(tree) + 1} 项`"
                    aria-keyshortcuts="ArrowUp ArrowDown" data-ai-action="custom-product-tree.reorder"
                    @dragstart.stop="startCustomTreeDrag(tree, $event)"
                    @dragend="clearCustomTreeDrag" @keydown="handleCustomTreeOrderKeydown(tree, $event)"
                  ><GripVertical :size="14" aria-hidden="true" /></button>
                  <span>{{ tree.name }}</span>
                </div></td>
                <td data-label="说明" class="general-tree-table__description">{{ tree.description || "无" }}</td>
                <td data-label="类型"><span :class="['general-tree-type', `is-${tree.productType}`]">{{ customProductTreeTypeLabel(tree.productType) }}</span></td>
                <td data-label="排序值" class="general-tree-table__numeric">{{ tree.sortOrder }}</td>
                <td data-label="状态"><span :class="tree.active ? 'general-tree-status' : 'general-tree-status general-tree-status--inactive'">{{ tree.active ? "已启用" : "已停用" }}</span></td>
                <td data-label="节点数" class="general-tree-table__numeric">{{ tree.nodeCount }}</td>
                <td data-label="操作">
                  <div class="general-tree-actions">
                    <button type="button" class="general-tree-action" :aria-label="`修改${tree.name}`" :disabled="customTreeOperationsLocked" data-ai-action="custom-product-tree.edit" @click="openCustomTreeEdit(tree)"><Pencil :size="14" aria-hidden="true" />修改</button>
                    <button type="button" class="general-tree-action" :aria-label="`管理${tree.name}的节点`" :disabled="customTreeOperationsLocked" data-ai-action="custom-product-tree.nodes.open" @click="openCustomTreeNodes(tree)"><Network :size="14" aria-hidden="true" />管理节点</button>
                    <button type="button" class="general-tree-action" :aria-label="`${tree.active ? '停用' : '恢复'}${tree.name}`" :disabled="customTreeOperationsLocked" :data-tree-active-id="tree.id" data-ai-action="custom-product-tree.active.toggle" @click="tree.active ? requestCustomTreeDeactivate(tree) : changeCustomTreeActive(tree, true)"><component :is="tree.active ? Ban : RotateCcw" :size="14" aria-hidden="true" />{{ tree.active ? "停用" : "恢复" }}</button>
                    <button type="button" class="general-tree-action general-tree-action--danger" :aria-label="`删除${tree.name}`" :disabled="customTreeOperationsLocked" :data-tree-delete-id="tree.id" data-ai-action="custom-product-tree.delete" @click="requestCustomTreeDelete(tree)"><Trash2 :size="14" aria-hidden="true" />删除</button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section v-if="canManageConfiguration && retentionLoaded" class="general-card" aria-labelledby="retention-heading">
        <div class="general-card__heading">
          <h2 id="retention-heading">滑动保留附件数</h2>
          <label class="general-toggle">
            <input v-model="draftRetention.enabled" type="checkbox" :disabled="savingRetention" @change="persistEnabledChange" />
            <span aria-hidden="true"></span>
            <strong>{{ draftRetention.enabled ? "已启用" : "已关闭" }}</strong>
          </label>
        </div>

        <div class="general-form-grid">
          <label>
            <span>保留最新版本数</span>
            <input
              v-model.number="draftRetention.retainedVersionCount"
              type="number"
              min="1"
              max="10000"
              step="1"
              inputmode="numeric"
              :disabled="savingRetention"
              @input="scheduleRetentionChange"
              @blur="commitRetentionChange"
              @keydown.enter.prevent="commitRetentionChange"
            />
          </label>
        </div>
        <p v-if="validationError" class="general-field-error" role="alert">{{ validationError }}</p>
      </section>

      <section v-if="appearanceLoaded" class="general-card" aria-labelledby="appearance-heading">
        <div class="general-card__heading">
          <h2 id="appearance-heading">画板外观</h2>
        </div>

        <div class="canvas-appearance-fields">
          <label class="canvas-gray-field">
            <span>画板颜色</span>
            <span class="canvas-gray-control">
              <i class="canvas-color-preview" :style="appearancePreviewStyle" aria-hidden="true"></i>
              <input
                v-model.number="draftAppearance.backgroundGray"
                type="range"
                min="0"
                max="255"
                step="1"
                :disabled="savingAppearance"
                aria-label="画板颜色深浅"
                @input="previewAppearance"
                @change="persistAppearanceConfiguration"
              />
              <output aria-live="polite">{{ appearanceHex }}</output>
            </span>
            <span class="canvas-gray-scale" aria-hidden="true"><b>最深</b><b>最浅</b></span>
          </label>

          <div class="canvas-grid-setting">
            <span>网格点</span>
            <label class="general-toggle">
              <input
                v-model="draftAppearance.showGrid"
                type="checkbox"
                :disabled="savingAppearance"
                @change="commitAppearanceChange"
              />
              <span aria-hidden="true"></span>
              <strong>{{ draftAppearance.showGrid ? "显示" : "隐藏" }}</strong>
            </label>
          </div>
        </div>
      </section>
    </div>

    <CustomProductTreeDialog
      ref="customTreeCreateDialogRef"
      :open="customTreeCreateOpen"
      :tree="customTreeSelected"
      :saving="customTreeCreateSaving"
      :error="customTreeCreateError"
      allow-product-type-edit
      @close="closeCustomTreeCreate"
      @submit="submitCustomTreeCreate"
    />

    <UnsavedChangesDialog
      :open="Boolean(pendingActiveTree)"
      title="停用产品目录树？"
      :message="`“${pendingActiveTree?.name || ''}”停用后不再用于新业务，不会删除目录树或历史引用。${customTreeActionError ? `停用失败：${customTreeActionError}` : ''}`"
      cancel-text="取消"
      confirm-text="确认停用"
      confirm-tone="danger"
      :busy="customTreeActiveSaving"
      :restore-focus="false"
      fallback-focus-selector=".general-card-action:not([disabled])"
      @cancel="cancelCustomTreeDeactivate"
      @confirm="changeCustomTreeActive(pendingActiveTree, false)"
    />

    <UnsavedChangesDialog
      :open="Boolean(pendingDeleteTree)"
      title="删除产品目录树？"
      :message="`确认删除“${pendingDeleteTree?.name || ''}”及其中所有节点？未删除的需求、项目或版本线仍有引用时不能删除；仅有历史引用时保留历史归属，否则永久删除。删除后不能恢复，可在节点画板停用目录树。`"
      cancel-text="取消"
      confirm-text="删除"
      confirm-tone="danger"
      :busy="customTreeDeleteSaving"
      :restore-focus="false"
      fallback-focus-selector=".general-card-action:not([disabled])"
      @cancel="cancelCustomTreeDelete"
      @confirm="confirmCustomTreeDelete"
    />

    <UnsavedChangesDialog
      :open="riskWarningOpen"
      title="附件保留风险提示"
      :message="riskMessage"
      cancel-text="取消"
      confirm-text="确认启用"
      @cancel="cancelRiskWarning"
      @confirm="confirmRiskWarning"
    />
  </div>
</template>

<style scoped>
.general-settings { min-width: 0; min-height: 0; flex: 1 1 auto; overflow: auto; background: #f5f7fa; color: #182230; }
.general-settings__header { display: flex; min-height: 78px; align-items: center; justify-content: space-between; gap: 20px; border-bottom: 1px solid #dbe2ea; background: #fff; padding: 16px 22px; }
.general-settings__header h1, .general-card h2 { margin: 0; letter-spacing: 0; }
.general-settings__header h1 { font-size: 17px; font-weight: 750; }
.general-save-status { color: #667085; font-size: 12px; font-weight: 650; }
.general-alert { display: flex; align-items: center; justify-content: space-between; gap: 12px; border-bottom: 1px solid #efc7c7; background: #fff1f1; padding: 10px 22px; color: #a12c2c; font-size: 12px; }
.general-link-button { display: inline-flex; align-items: center; gap: 5px; border: 0; background: transparent; color: inherit; font-weight: 700; }
.general-settings__content { display: grid; grid-template-columns: minmax(0, 1fr); align-items: start; gap: 16px; padding: 20px 22px; }
.general-card { min-width: 0; border: 1px solid #dbe2ea; border-radius: 7px; background: #fff; padding: 20px; }
.general-card__heading { display: flex; min-height: 36px; align-items: flex-start; justify-content: space-between; gap: 20px; }
.general-card__heading h2 { font-size: 14px; font-weight: 750; }
.general-card-action { display: inline-flex; min-height: 36px; flex: 0 0 auto; align-items: center; justify-content: center; gap: 6px; border: 1px solid #cbd5df; border-radius: 6px; background: #f8fafc; padding: 0 12px; color: #344054; cursor: pointer; font-size: 12px; font-weight: 750; }
.general-card-action:hover { border-color: #93c5fd; background: #f8fbff; color: #1d4ed8; }
.general-card-action:focus-visible { border-color: #60a5fa; outline: none; box-shadow: 0 0 0 3px rgb(96 165 250 / 13%); }
.general-card-action:disabled { cursor: not-allowed; opacity: .55; }
.general-tree-list { min-width: 0; margin-top: 16px; overflow-x: auto; }
.general-tree-table { width: 100%; min-width: 1120px; border-collapse: collapse; table-layout: fixed; color: #344054; font-size: 12px; }
.general-tree-table th { border-bottom: 1px solid #dce3ea; background: #f8fafc; padding: 8px; color: #687386; font-weight: 700; text-align: left; }
.general-tree-table td { min-width: 0; border-bottom: 1px solid #dce3ea; padding: 8px; overflow-wrap: anywhere; vertical-align: middle; }
.general-tree-table tbody tr:hover { background: #f8fbff; }
.general-tree-table tbody tr.general-tree-table__archive { background: #f8fafc; }
.general-tree-table tbody tr.is-tree-dragging { opacity: .55; }
.general-tree-table tbody tr.is-drop-before > td { box-shadow: inset 0 2px 0 #246bfe; }
.general-tree-table tbody tr.is-drop-after > td { box-shadow: inset 0 -2px 0 #246bfe; }
.general-tree-table th:nth-child(1) { width: 18%; padding-left: 36px; }
.general-tree-table th:nth-child(2) { width: 18%; }
.general-tree-table th:nth-child(3) { width: 9%; }
.general-tree-table th:nth-child(4), .general-tree-table th:nth-child(5), .general-tree-table th:nth-child(6) { width: 8%; }
.general-tree-table th:nth-child(7) { width: 31%; }
.general-tree-table__numeric { font-variant-numeric: tabular-nums; }
.general-tree-table__name-content { display: flex; min-width: 0; align-items: center; gap: 4px; }
.general-tree-table__name-content > span:last-child { min-width: 0; overflow-wrap: anywhere; }
.general-tree-drag-placeholder { display: inline-block; width: 24px; height: 28px; flex: 0 0 24px; }
.general-tree-drag-handle { display: inline-flex; width: 24px; height: 28px; flex: 0 0 24px; align-items: center; justify-content: center; border: 0; border-radius: 5px; background: transparent; color: #8a98aa; cursor: grab; }
.general-tree-drag-handle:hover:not(:disabled) { background: #eef4ff; color: #246bfe; }
.general-tree-drag-handle:active { cursor: grabbing; }
.general-tree-drag-handle:focus-visible { outline: 2px solid #246bfe; outline-offset: 1px; }
.general-tree-drag-handle:disabled { cursor: not-allowed; opacity: .4; }
.general-tree-table__name { color: #182230; font-weight: 700; }
.general-tree-table__description { color: #667085; white-space: pre-wrap; }
.general-tree-status { display: inline-block; border-radius: 4px; background: #ecfdf3; padding: 3px 6px; color: #027a48; white-space: nowrap; }
.general-tree-status--inactive { background: #f2f4f7; color: #667085; }
.general-tree-type { display: inline-block; border-radius: 4px; background: #e9f0ff; padding: 3px 6px; color: #1f57c9; font-weight: 700; white-space: nowrap; }
.general-tree-type.is-software { background: #ecfdf3; color: #047857; }
.general-tree-actions { display: flex; flex-wrap: wrap; gap: 6px; }
.general-tree-action { display: inline-flex; min-height: 32px; align-items: center; justify-content: center; gap: 4px; border: 1px solid #cbd5df; border-radius: 5px; background: #fff; padding: 0 7px; color: #344054; cursor: pointer; font-size: 12px; white-space: nowrap; }
.general-tree-action:hover:not(:disabled) { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; }
.general-tree-action--danger { border-color: #fecaca; color: #b42318; }
.general-tree-action--danger:hover:not(:disabled) { border-color: #fca5a5; background: #fef2f2; color: #991b1b; }
.general-tree-action:focus-visible { outline: 2px solid #60a5fa; outline-offset: 2px; }
.general-tree-action:disabled { cursor: not-allowed; opacity: .55; }
.general-tree-message { display: flex; min-height: 40px; align-items: center; justify-content: space-between; gap: 10px; margin: 14px 0 0; color: #667085; font-size: 12px; overflow-wrap: anywhere; }
.general-tree-message--error { color: #b42318; }
.general-toggle { display: inline-flex; min-height: 36px; align-items: center; gap: 8px; cursor: pointer; font-size: 12px; }
.general-toggle input { position: absolute; width: 1px; height: 1px; overflow: hidden; opacity: 0; }
.general-toggle > span { position: relative; width: 36px; height: 20px; border: 1px solid #b7c2cf; border-radius: 10px; background: #dbe2ea; }
.general-toggle > span::after { position: absolute; top: 2px; left: 2px; width: 14px; height: 14px; border-radius: 50%; background: #fff; content: ""; }
.general-toggle input:checked + span { border-color: #246bdb; background: #246bdb; }
.general-toggle input:checked + span::after { left: 18px; }
.general-toggle input:focus-visible + span { outline: 2px solid #7ba8ef; outline-offset: 2px; }
.general-toggle input:disabled + span { cursor: not-allowed; opacity: .55; }
.general-form-grid { display: grid; max-width: 360px; grid-template-columns: minmax(0, 1fr); gap: 18px; margin-top: 18px; }
.general-form-grid label, .canvas-gray-field { display: grid; gap: 7px; color: #344054; font-size: 12px; font-weight: 700; }
.general-form-grid input { width: 100%; min-height: 38px; border: 1px solid #cbd5df; border-radius: 5px; background: #fff; padding: 0 10px; color: #182230; font-variant-numeric: tabular-nums; outline: none; }
.general-form-grid input:focus { border-color: #5790e5; box-shadow: 0 0 0 2px rgb(36 107 219 / 12%); }
.general-field-error { margin: 12px 0 0; color: #b42318; font-size: 12px; }
.canvas-appearance-fields { display: grid; gap: 18px; margin-top: 18px; }
.canvas-gray-control { display: grid; grid-template-columns: 38px minmax(0, 1fr) 64px; align-items: center; gap: 10px; }
.canvas-color-preview { display: block; width: 38px; height: 38px; box-sizing: border-box; border: 1px solid #98a2b3; border-radius: 5px; }
.canvas-gray-control input { width: 100%; min-width: 0; height: 22px; appearance: none; border: 1px solid #98a2b3; border-radius: 4px; background: linear-gradient(to right, #000, #fff); cursor: pointer; }
.canvas-gray-control input::-webkit-slider-thumb { width: 18px; height: 26px; appearance: none; border: 2px solid #246bdb; border-radius: 4px; background: #fff; box-shadow: 0 1px 3px rgb(15 23 42 / 24%); }
.canvas-gray-control input::-moz-range-thumb { width: 15px; height: 22px; border: 2px solid #246bdb; border-radius: 4px; background: #fff; box-shadow: 0 1px 3px rgb(15 23 42 / 24%); }
.canvas-gray-control input:focus-visible { outline: 2px solid #7ba8ef; outline-offset: 2px; }
.canvas-gray-control input:disabled { cursor: not-allowed; opacity: .55; }
.canvas-gray-control output { color: #475467; font-size: 11px; font-variant-numeric: tabular-nums; text-align: right; }
.canvas-gray-scale { display: flex; justify-content: space-between; padding-left: 48px; color: #7c8797; font-size: 10px; font-weight: 600; }
.canvas-grid-setting { display: flex; min-height: 40px; align-items: center; justify-content: space-between; gap: 20px; border-top: 1px solid #eaecf0; padding-top: 13px; color: #344054; font-size: 12px; font-weight: 700; }

</style>
