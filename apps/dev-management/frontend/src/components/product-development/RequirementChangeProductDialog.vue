<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { X } from "@lucide/vue";
import { changeRequirementProduct, getCustomProductTree, listCustomProductTrees, toErrorMessage } from "@/api/dev-management";
import { useSharedProductCatalog } from "@/data/useSharedProductCatalog";
import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import RequirementProductDirectoryFilter from "./RequirementProductDirectoryFilter.vue";
import { buildRequirementProductTree } from "./requirement-product-tree.js";
import { buildProductDirectoryPickerItems, productDirectoryScopeKey } from "./requirement-product-directory-filter.js";
import { productTransferSelection, requiresProductTransferStageReset } from "./requirement-product-transfer.js";

const props = defineProps({ open: Boolean, requirement: { type: Object, default: null }, kind: { type: String, required: true } });
const emit = defineEmits(["close", "changed", "busy-change"]);
const catalog = useSharedProductCatalog();
const roots = ref([]);
const details = ref(new Map());
const loadingTrees = ref(new Set());
const treeErrors = ref(new Map());
const loading = ref(false);
const loadError = ref("");
const error = ref("");
const selection = ref(null);
const stageConfirmed = ref(false);
const saving = ref(false);
const discardOpen = ref(false);
const dialog = ref(null);
const titleId = `change-product-${useId()}`;
let previousFocus = null;
let generation = 0;
let pendingLeave = null;
let requestTimestamp = "";
const selected = computed(() => productTransferSelection(selection.value, details.value));
const resetStage = computed(() => requiresProductTransferStageReset(props.kind, selected.value?.kind, props.requirement?.stage));
const dirty = computed(() => Boolean(selection.value));
const items = computed(() => buildProductDirectoryPickerItems({
  archiveTree: buildRequirementProductTree([], catalog.items.value, catalog.taxonomy.value),
  customTrees: roots.value, customTreeDetails: details.value, loadingTreeIds: loadingTrees.value, treeErrors: treeErrors.value,
}));
watch(saving, (value) => emit("busy-change", value), { flush: "sync" });
watch(selection, () => { stageConfirmed.value = false; error.value = ""; });

async function loadRoots() {
  const current = generation;
  loading.value = true;
  const results = await Promise.allSettled([listCustomProductTrees(), catalog.load()]);
  if (!props.open || current !== generation) return;
  if (results[0].status === "fulfilled") roots.value = results[0].value.filter((tree) => tree.active !== false);
  loadError.value = results.some((result) => result.status === "rejected") ? "部分产品目录加载失败，可重试或选择已加载目录。" : "";
  loading.value = false;
}

async function loadTree(id) {
  if (loadingTrees.value.has(Number(id))) return;
  const current = generation;
  loadingTrees.value = new Set([...loadingTrees.value, Number(id)]);
  treeErrors.value.delete(Number(id));
  try {
    const tree = await getCustomProductTree(id);
    if (!props.open || current !== generation) return;
    details.value = new Map(details.value).set(Number(id), tree);
  } catch (reason) {
    if (props.open && current === generation) treeErrors.value = new Map(treeErrors.value).set(Number(id), toErrorMessage(reason));
  } finally {
    if (current === generation) loadingTrees.value = new Set([...loadingTrees.value].filter((value) => value !== Number(id)));
  }
}

function finishClose() {
  const action = pendingLeave;
  pendingLeave = null;
  discardOpen.value = false;
  emit("close");
  if (typeof action === "function") nextTick(action);
}
function requestClose() {
  if (saving.value || discardOpen.value) return;
  if (dirty.value) discardOpen.value = true;
  else finishClose();
}
function requestLeave(action) {
  if (!props.open) return false;
  pendingLeave = action;
  requestClose();
  return true;
}
function beforeUnload(event) {
  if (!props.open || (!dirty.value && !saving.value)) return;
  event.preventDefault();
  event.returnValue = "";
}
function keydown(event) {
  if (!props.open || discardOpen.value) return;
  if (event.key === "Escape") {
    // Nested selectors own Escape while their menu is open.
    if (dialog.value?.querySelector('[aria-expanded="true"]')) return;
    event.preventDefault(); event.stopImmediatePropagation(); requestClose();
  }
  if (event.key !== "Tab") return;
  const controls = [...dialog.value.querySelectorAll('button:not([disabled]), input:not([disabled]), [tabindex="0"]')].filter((element) => element.getClientRects().length);
  const first = controls[0] || dialog.value, last = controls.at(-1) || dialog.value;
  if (event.shiftKey && (document.activeElement === first || !dialog.value.contains(document.activeElement))) { event.preventDefault(); last.focus(); }
  else if (!event.shiftKey && (document.activeElement === last || !dialog.value.contains(document.activeElement))) { event.preventDefault(); first.focus(); }
}
async function submit() {
  if (saving.value || !selected.value || (resetStage.value && !stageConfirmed.value)) return;
  const current = generation;
  saving.value = true; error.value = "";
  try {
    const result = await changeRequirementProduct(props.kind, props.requirement.id, {
      ...selected.value.payload, expectedUpdatedAt: requestTimestamp, confirmStageReset: resetStage.value && stageConfirmed.value,
    });
    if (current !== generation || !props.open) return;
    pendingLeave = null;
    emit("changed", { ...result, sourceKind: props.kind, sourceId: props.requirement.id });
    emit("close");
  } catch (reason) {
    if (current === generation) error.value = toErrorMessage(reason, "更改产品归属失败，请重试");
  } finally {
    if (current === generation) saving.value = false;
  }
}
watch(() => props.open, async (open) => {
  generation += 1;
  if (!open) {
    window.removeEventListener("keydown", keydown, true);
    window.removeEventListener("beforeunload", beforeUnload);
    return;
  }
  previousFocus = document.activeElement;
  requestTimestamp = props.requirement?.updatedAt;
  selection.value = null; error.value = ""; loadError.value = ""; stageConfirmed.value = false; discardOpen.value = false;
  details.value = new Map(); loadingTrees.value = new Set(); treeErrors.value = new Map();
  window.addEventListener("keydown", keydown, true);
  window.addEventListener("beforeunload", beforeUnload);
  await nextTick(); dialog.value?.focus();
  void loadRoots();
});
function restoreFocus() {
  if (props.open) return;
  if (previousFocus?.isConnected && !previousFocus.closest("[inert]")) previousFocus.focus({ preventScroll: true });
  previousFocus = null;
}
onBeforeUnmount(() => {
  generation += 1;
  window.removeEventListener("keydown", keydown, true);
  window.removeEventListener("beforeunload", beforeUnload);
});
defineExpose({ hasPendingChanges: () => props.open, requestLeave });
</script>

<template>
  <Teleport to="body">
    <DevManagementLayerTransition kind="dialog" @after-leave="restoreFocus">
      <div v-if="open" class="product-transfer-layer" v-backdrop-dismiss="requestClose">
        <section ref="dialog" class="product-transfer-dialog" role="dialog" aria-modal="true" :aria-labelledby="titleId" :aria-busy="saving" tabindex="-1" data-dev-management-layer-panel>
          <header><h2 :id="titleId">更改产品归属</h2><button type="button" class="product-icon-button" aria-label="关闭更改产品归属" :disabled="saving" @click="requestClose"><X :size="18" /></button></header>
          <div class="product-transfer-body">
            <p>{{ requirement?.title }}<br />选择软件目录将转为软件需求，选择硬件目录或产品档案将转为硬件需求。</p>
            <fieldset :disabled="saving" :inert="saving || undefined"><legend>目标产品域、目录或产品</legend>
              <RequirementProductDirectoryFilter :items="items" :selected-key="selection ? productDirectoryScopeKey(selection) : ''" :loading="loading" :error="loadError" @select="selection = $event" @expand-tree="loadTree" @retry-tree="loadTree" @retry-roots="loadRoots" />
            </fieldset>
            <p v-if="!selected">请选择具体产品域、目录或产品；目录树本身不能作为归属。</p>
            <p v-else role="status">变更后：{{ selected.kind === 'software' ? '软件需求' : '硬件需求' }}。原编号、内容、附件及关联保留；关联范围不匹配时无法更改。</p>
            <label v-if="resetStage" class="product-transfer-confirm"><input v-model="stageConfirmed" type="checkbox" :disabled="saving" />确认将“{{ requirement.stage }}”改为“未排期”。此操作不代表审核通过。</label>
            <p v-if="error" role="alert" class="product-transfer-error">{{ error }}</p>
          </div>
          <footer><button type="button" class="product-button product-button--quiet" :disabled="saving" @click="requestClose">取消</button><button type="button" class="product-button product-button--primary" :disabled="saving || !selected || (resetStage && !stageConfirmed)" data-ai-action="requirement.change-product.confirm" @click="submit">{{ saving ? '正在更改...' : '确认更改' }}</button></footer>
        </section>
      </div>
    </DevManagementLayerTransition>
  </Teleport>
  <UnsavedChangesDialog :open="discardOpen" title="放弃产品归属修改？" message="尚未确认的产品归属不会保存。" appearance="dev-management" @cancel="discardOpen = false; pendingLeave = null" @confirm="finishClose" />
</template>

<style scoped>
.product-transfer-layer { position: fixed; inset: 0; z-index: 1750; display: flex; align-items: center; justify-content: center; background: rgb(15 23 42 / 28%); padding: 16px; }
.product-transfer-dialog { width: min(620px, calc(var(--platform-layout-width, 100vw) - 32px)); max-height: calc(100dvh - 32px); display: flex; flex-direction: column; border: 1px solid var(--mj-border, #e2e8f0); border-radius: 8px; background: #fff; color: #334155; box-shadow: 0 22px 60px rgb(15 23 42 / 22%); }
header, footer { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 16px 20px; }
header { border-bottom: 1px solid #e2e8f0; } h2 { margin: 0; font-size: 16px; }
footer { justify-content: flex-end; border-top: 1px solid #e2e8f0; }
.product-transfer-body { padding: 18px 20px; overflow-y: auto; min-height: 0; display: grid; gap: 16px; }
p { margin: 0; font-size: 13px; line-height: 1.7; overflow-wrap: anywhere; color: #64748b; }
fieldset { border: 0; padding: 0; margin: 0; min-width: 0; } legend { font-size: 13px; font-weight: 600; margin-bottom: 8px; }
.product-transfer-confirm { display: flex; gap: 8px; align-items: flex-start; font-size: 13px; line-height: 1.6; }
.product-transfer-error { color: #b42318; }
.product-transfer-body :deep(.product-directory-menu) { position: relative; top: auto; width: 100%; box-sizing: border-box; margin-top: 6px; max-height: min(360px, 45dvh); }
.product-button { display: inline-flex; min-height: 34px; align-items: center; justify-content: center; border: 1px solid var(--mj-border, #dbe5ef); border-radius: 6px; padding: 0 12px; color: var(--mj-text-body, #475569); background: #fff; font-size: 12px; font-weight: 750; cursor: pointer; }
.product-button--primary { border-color: var(--mj-primary, #2563eb); background: var(--mj-primary, #2563eb); color: #fff; }
.product-button--primary:hover:not(:disabled) { background: var(--mj-primary-hover, #1d4ed8); }
.product-button--quiet:hover:not(:disabled), .product-icon-button:hover:not(:disabled) { background: var(--mj-surface-muted, #f8fafc); }
.product-icon-button { display: inline-flex; width: 32px; height: 32px; align-items: center; justify-content: center; border: 0; border-radius: 6px; background: transparent; color: #64748b; cursor: pointer; }
button:disabled { opacity: .55; cursor: not-allowed; }
button:focus-visible, input:focus-visible { outline: 2px solid var(--mj-primary, #2563eb); outline-offset: 2px; }
</style>
