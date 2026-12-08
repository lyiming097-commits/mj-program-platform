<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { ArrowRight, FolderInput } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";

import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";
import RequirementProductDirectoryFilter from "./RequirementProductDirectoryFilter.vue";
import {
  canMoveCustomProductNodeTo,
  customProductNodeMoveTargetKeys,
  customProductNodeMoveTargetPath,
  customProductNodePath,
  customProductNodeSubtreeSize,
} from "./custom-product-node-move.js";
import { productDirectoryScopeKey } from "./requirement-product-directory-filter.js";

const props = defineProps({
  open: { type: Boolean, default: false },
  tree: { type: Object, default: null },
  sourceNodeId: { type: [String, Number], default: null },
  initialTargetId: { type: [String, Number], default: null },
  returnFocus: { type: Object, default: null },
  busy: { type: Boolean, default: false },
  errorMessage: { type: String, default: "" },
});
const emit = defineEmits(["cancel", "confirm"]);

const selectedTargetId = ref(null);
const panelRef = ref(null);
let previousFocus = null;

const sourceNode = computed(() => props.tree?.nodes?.find(
  (node) => Number(node.id) === Number(props.sourceNodeId),
) || null);
const selectedTarget = computed(() => props.tree?.nodes?.find(
  (node) => Number(node.id) === Number(selectedTargetId.value),
) || null);
const selectableKeys = computed(() => customProductNodeMoveTargetKeys(props.tree, sourceNode.value));
const pickerItems = computed(() => ([{
  id: Number(props.tree?.id),
  name: String(props.tree?.name || "自定义产品目录"),
  active: props.tree?.active !== false,
  productType: props.tree?.productType,
}].filter((tree) => tree.id).length
  ? (() => {
    const tree = {
      id: Number(props.tree.id),
      name: String(props.tree.name || "自定义产品目录"),
      active: props.tree.active !== false,
      productType: props.tree.productType,
    };
    return [{ tree, detail: props.tree }];
  })()
  : []));
const directoryItems = computed(() => {
  if (!pickerItems.value.length) return [];
  const { tree, detail } = pickerItems.value[0];
  const rootKey = productDirectoryScopeKey({ source: "custom", treeId: tree.id });
  const customNodes = (detail.nodes || []).map((node) => ({
    ...node,
    path: node.path || [],
  }));
  function build(parentId, parentKey, depth, parentPath) {
    return customNodes.filter((node) => Number(node.parentId || 0) === Number(parentId || 0))
      .slice().sort((a, b) => Number(a.sortOrder || 0) - Number(b.sortOrder || 0)
        || Number(a.id) - Number(b.id))
      .map((node) => {
        const key = productDirectoryScopeKey({ source: "custom", treeId: tree.id, nodeId: node.id });
        const isProduct = node.kind === "product";
        const label = String(isProduct ? node.abbreviation || node.name : node.name || "未命名节点");
        const path = [...parentPath, label];
        const children = build(node.id, key, depth + 1, path);
        return {
          key,
          parentKey,
          depth,
          label: node.effectiveActive === false ? `${label}（已停用）` : label,
          metaLabel: `${node.kind === "domain" ? "产品域" : node.kind === "product" ? "产品" : node.levelLabel || "目录"}${node.effectiveActive === false ? " · 已停用" : ""}`,
          pathLabels: path,
          displayLabel: path.join(" / "),
          keywords: [tree.name, ...path, node.model, node.internalCode, node.kind].filter(Boolean).join(" "),
          scope: { source: "custom", treeId: tree.id, nodeId: Number(node.id) },
          children,
          hasChildren: children.length > 0,
          loaded: true,
          loading: false,
          error: "",
          isProduct,
          isHistorical: node.effectiveActive === false,
          thumbnailUrl: isProduct && node.hasCover ? node.coverThumbnailUrl : "",
        };
      });
  }
  const treeLabel = String(tree.name || "自定义产品目录");
  return [{
    key: rootKey,
    parentKey: null,
    depth: 1,
    label: treeLabel,
    metaLabel: "当前自定义产品目录",
    pathLabels: [treeLabel],
    displayLabel: treeLabel,
    keywords: treeLabel,
    scope: { source: "custom", treeId: tree.id, nodeId: null },
    children: build(null, rootKey, 2, [treeLabel]),
    hasChildren: customNodes.some((node) => node.parentId == null),
    loaded: true,
    loading: false,
    error: "",
    isProduct: false,
    isHistorical: false,
    thumbnailUrl: "",
  }];
});
const selectedKey = computed(() => selectedTarget.value
  ? productDirectoryScopeKey({ source: "custom", treeId: props.tree?.id, nodeId: selectedTarget.value.id })
  : productDirectoryScopeKey({ source: "custom", treeId: props.tree?.id }));
const sourcePath = computed(() => customProductNodePath(props.tree, sourceNode.value));
const targetPath = computed(() => selectedTarget.value
  ? customProductNodeMoveTargetPath(props.tree, sourceNode.value, selectedTarget.value)
  : []);
const descendantCount = computed(() => customProductNodeSubtreeSize(props.tree, sourceNode.value));
const sourceLabel = computed(() => sourceNode.value?.kind === "product" ? "产品" : "目录");
const confirmDisabled = computed(() => (
  !selectedTarget.value
  || !canMoveCustomProductNodeTo(props.tree, sourceNode.value, selectedTarget.value)
));

function selectTarget(scope) {
  const targetId = Number(scope?.nodeId);
  const target = props.tree?.nodes?.find((node) => Number(node.id) === targetId);
  if (target && canMoveCustomProductNodeTo(props.tree, sourceNode.value, target)) {
    selectedTargetId.value = targetId;
  }
}

function requestClose() {
  if (!props.busy) emit("cancel");
}

function focusableElements() {
  return [...(panelRef.value?.querySelectorAll(
    "button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex='-1'])",
  ) || [])].filter((element) => element.getClientRects().length > 0);
}

function handleKeydown(event) {
  if (!props.open) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    requestClose();
    return;
  }
  if (event.key !== "Tab") return;
  const focusable = focusableElements();
  const first = focusable[0] || panelRef.value;
  const last = focusable.at(-1) || panelRef.value;
  if (event.shiftKey && (document.activeElement === first || !panelRef.value?.contains(document.activeElement))) {
    event.preventDefault();
    last?.focus?.();
  } else if (!event.shiftKey && (document.activeElement === last || !panelRef.value?.contains(document.activeElement))) {
    event.preventDefault();
    first?.focus?.();
  }
}

watch(() => [props.open, props.sourceNodeId, props.initialTargetId, props.tree?.id], async ([open]) => {
  if (open) {
    previousFocus = props.returnFocus?.isConnected ? props.returnFocus : document.activeElement;
    const targetId = Number(props.initialTargetId);
    const target = props.tree?.nodes?.find((node) => Number(node.id) === targetId);
    selectedTargetId.value = target && canMoveCustomProductNodeTo(props.tree, sourceNode.value, target)
      ? targetId : null;
    window.addEventListener("keydown", handleKeydown, true);
    await nextTick();
    (panelRef.value?.querySelector(".product-directory-trigger")
      || panelRef.value?.querySelector("button:not([disabled])")
      || panelRef.value)?.focus?.();
  } else {
    window.removeEventListener("keydown", handleKeydown, true);
  }
});

async function restoreFocus() {
  const target = previousFocus;
  previousFocus = null;
  await nextTick();
  target?.isConnected && target.focus?.({ preventScroll: true });
}

onBeforeUnmount(() => window.removeEventListener("keydown", handleKeydown, true));
</script>

<template>
  <Teleport to="body">
    <DevManagementLayerTransition kind="dialog" @after-leave="restoreFocus">
      <div
        v-if="open"
        v-backdrop-dismiss="requestClose"
        class="custom-node-move-backdrop"
        @keydown="handleKeydown"
      >
        <section
          ref="panelRef"
          class="custom-node-move-dialog"
          role="dialog"
          aria-modal="true"
          aria-labelledby="custom-node-move-title"
          aria-describedby="custom-node-move-description"
          :aria-busy="busy"
          tabindex="-1"
          data-custom-node-move-dialog
          @pointerdown.stop
          @click.stop
        >
          <header class="custom-node-move-head">
            <span class="custom-node-move-icon" aria-hidden="true"><FolderInput :size="18" /></span>
            <div>
              <h2 id="custom-node-move-title">移动{{ sourceLabel }}</h2>
              <p id="custom-node-move-description">仅可移动到当前目录树中的有效产品域或目录。</p>
            </div>
          </header>

          <div class="custom-node-move-body">
            <div class="custom-node-move-picker">
              <label>目标目录</label>
              <RequirementProductDirectoryFilter
                :items="directoryItems"
                :selected-key="selectedKey"
                mode="ownership"
                :selectable-keys="selectableKeys"
                @select="selectTarget"
              />
              <small>产品节点不能作为目标；不能选择自身、下级目录或停用路径。</small>
            </div>

            <dl v-if="selectedTarget" class="custom-node-move-paths">
              <div>
                <dt>原路径</dt>
                <dd>{{ sourcePath.join(" / ") }}</dd>
              </div>
              <div class="custom-node-move-arrow" aria-hidden="true"><ArrowRight :size="16" /></div>
              <div>
                <dt>目标路径</dt>
                <dd>{{ targetPath.join(" / ") }}</dd>
              </div>
            </dl>
            <p v-if="sourceNode?.kind === 'directory'" class="custom-node-move-note">
              将连同全部 {{ descendantCount }} 个下级节点（包括停用节点）一起移动，节点 ID、产品关联和启停状态保持不变。
            </p>
            <p v-if="errorMessage" class="custom-node-move-error" role="alert">{{ errorMessage }}</p>
          </div>

          <footer class="custom-node-move-actions">
            <button type="button" class="custom-node-move-button is-quiet" :disabled="busy" @click="requestClose">取消</button>
            <button
              type="button"
              class="custom-node-move-button is-primary"
              :disabled="busy || confirmDisabled"
              data-ai-action="custom-product-node.move.confirm"
              @click="emit('confirm', { targetId: Number(selectedTarget.id) })"
            >
              {{ busy ? "正在移动..." : `确认移动${sourceLabel}` }}
            </button>
          </footer>
        </section>
      </div>
    </DevManagementLayerTransition>
  </Teleport>
</template>

<style scoped>
.custom-node-move-backdrop { position: fixed; z-index: 2300; inset: 0; display: flex; align-items: center; justify-content: center; background: rgb(15 23 42 / 28%); padding: 16px; }
.custom-node-move-dialog { display: flex; width: min(560px, calc(var(--platform-layout-width, 100vw) - 32px)); max-height: min(720px, calc(100dvh - 32px)); min-width: 0; flex-direction: column; overflow: hidden; border: 1px solid #dbe5ef; border-radius: 10px; background: #fff; box-shadow: 0 22px 60px rgb(15 23 42 / 22%); outline: 0; }
.custom-node-move-head { display: flex; flex: 0 0 auto; align-items: center; gap: 11px; border-bottom: 1px solid #e2e8f0; padding: 16px 18px; }
.custom-node-move-head h2 { margin: 0; color: #0f172a; font-size: 16px; font-weight: 800; line-height: 22px; }
.custom-node-move-head p { margin: 3px 0 0; color: #64748b; font-size: 12px; line-height: 18px; }
.custom-node-move-icon { display: grid; width: 36px; height: 36px; flex: 0 0 36px; place-items: center; border-radius: 50%; background: #eff6ff; color: #2563eb; }
.custom-node-move-body { display: flex; min-height: 0; flex: 1 1 auto; flex-direction: column; gap: 12px; overflow: auto; padding: 16px 18px; }
.custom-node-move-picker { display: flex; min-width: 0; flex-direction: column; gap: 6px; }
.custom-node-move-picker > label { color: #334155; font-size: 12px; font-weight: 750; }
.custom-node-move-picker > small { color: #64748b; font-size: 11px; line-height: 16px; }
.custom-node-move-picker :deep(.product-directory-trigger) { min-height: 38px; }
.custom-node-move-paths { display: grid; grid-template-columns: minmax(0, 1fr) 24px minmax(0, 1fr); align-items: center; gap: 8px; margin: 0; border: 1px solid #e2e8f0; border-radius: 7px; background: #f8fafc; padding: 10px; }
.custom-node-move-paths > div:not(.custom-node-move-arrow) { min-width: 0; }
.custom-node-move-paths dt { margin-bottom: 4px; color: #64748b; font-size: 11px; font-weight: 750; }
.custom-node-move-paths dd { margin: 0; color: #1e293b; font-size: 12px; line-height: 18px; overflow-wrap: anywhere; }
.custom-node-move-arrow { display: flex; align-items: center; justify-content: center; color: #2563eb; }
.custom-node-move-note { margin: 0; border-left: 3px solid #f59e0b; background: #fffbeb; padding: 8px 10px; color: #92400e; font-size: 11px; line-height: 17px; }
.custom-node-move-error { margin: 0; color: #b91c1c; font-size: 12px; line-height: 18px; }
.custom-node-move-actions { display: flex; flex: 0 0 auto; justify-content: flex-end; gap: 8px; border-top: 1px solid #e2e8f0; background: #fbfdff; padding: 12px 18px; }
.custom-node-move-button { min-height: 36px; border: 1px solid transparent; border-radius: 6px; padding: 0 13px; font: inherit; font-size: 12px; font-weight: 750; cursor: pointer; }
.custom-node-move-button:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
.custom-node-move-button:disabled { cursor: not-allowed; opacity: .55; }
.custom-node-move-button.is-quiet { border-color: #dbe5ef; background: #fff; color: #475569; }
.custom-node-move-button.is-primary { background: #2563eb; color: #fff; }
</style>
