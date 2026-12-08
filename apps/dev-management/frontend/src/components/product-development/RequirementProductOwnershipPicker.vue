<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { getCustomProductTree, listCustomProductTrees, toErrorMessage } from "@/api/dev-management";
import { useSharedProductCatalog } from "@/data/useSharedProductCatalog";
import RequirementProductDirectoryFilter from "./RequirementProductDirectoryFilter.vue";
import RequirementProductCardPicker from "./RequirementProductCardPicker.vue";
import ProductCatalogCardPicker from "./ProductCatalogCardPicker.vue";
import { buildRequirementProductTree } from "./requirement-product-tree.js";
import { buildProductDirectoryPickerItems, productDirectoryScopeKey } from "./requirement-product-directory-filter.js";
import { productTransferSelection } from "./requirement-product-transfer.js";
import { customOwnershipCardContext } from "./requirement-product-ownership.js";
import { isSoftwareArchiveScope, softwareArchiveCatalog } from "./archive-requirement-classification.js";

const props = defineProps({
  initialScope: { type: Object, required: true },
  modelValue: { type: Object, default: null },
  currentLabel: { type: String, default: "" },
  selectedProduct: { type: Object, default: null },
  initialRequirement: { type: Object, default: null },
  productType: { type: String, default: "" },
  disabled: Boolean,
});
const emit = defineEmits(["change"]);
const catalog = useSharedProductCatalog();
const roots = ref([]);
const details = ref(new Map());
const loadingTrees = ref(new Set());
const treeErrors = ref(new Map());
const loading = ref(false);
const loadError = ref("");
const selection = ref(props.initialScope);
const selectedScope = computed(() => props.modelValue || selection.value);
const selectedTree = computed(() => details.value.get(Number(selectedScope.value.treeId)));
const customCards = computed(() => customOwnershipCardContext(selectedScope.value, selectedTree.value, props.initialRequirement));
const customCardsLoading = computed(() => loadingTrees.value.has(Number(selectedScope.value.treeId)));
const customCardsError = computed(() => treeErrors.value.get(Number(selectedScope.value.treeId)) || "");
const showArchiveCards = computed(() => selectedScope.value.source !== "custom"
  && Boolean(selectedScope.value.domain && selectedScope.value.categoryA && selectedScope.value.categoryB));
const archiveCategoryPath = computed(() => [
  selectedScope.value.domain,
  selectedScope.value.categoryA,
  selectedScope.value.categoryB,
  selectedScope.value.levelFour,
].filter(Boolean).join(" / "));
const archiveProducts = computed(() => catalog.items.value.filter((product) => (
  product.productDomain === selectedScope.value.domain
  && product.categoryA === selectedScope.value.categoryA
  && product.categoryB === selectedScope.value.categoryB
  && (!selectedScope.value.levelFour || product.levelFour === selectedScope.value.levelFour)
  && (props.productType !== "software" || isSoftwareArchiveScope({ productScopeLevel: "product", productArchiveId: product.productArchiveId }, catalog.meta.softwareRequirementScopes))
)));
const softwareCatalog = computed(() => softwareArchiveCatalog(catalog.items.value, catalog.taxonomy.value, catalog.meta.softwareRequirementScopes));
let mounted = true;
let loadRevision = 0;
const items = computed(() => buildProductDirectoryPickerItems({
  archiveTree: buildRequirementProductTree(
    [],
    props.productType === "software"
      ? softwareCatalog.value.items
      : catalog.items.value,
    props.productType === "software"
      ? softwareCatalog.value.taxonomy
      : catalog.allTaxonomy.value,
  ),
  customTrees: roots.value.filter((tree) => !props.productType || tree.productType === props.productType),
  customTreeDetails: details.value,
  loadingTreeIds: loadingTrees.value,
  treeErrors: treeErrors.value,
}));

function select(scope) {
  if (props.disabled) return;
  const transfer = productTransferSelection(scope, details.value, catalog.meta.softwareRequirementScopes);
  if (!transfer || (props.productType && transfer.kind !== props.productType)) return;
  selection.value = scope;
  emit("change", {
    scope,
    transfer,
    changed: productDirectoryScopeKey(scope) !== productDirectoryScopeKey(props.initialScope),
    tree: scope.source === "custom" ? details.value.get(Number(scope.treeId)) : null,
    product: scope.productId ? catalog.items.value.find((item) => Number(item.productArchiveId) === Number(scope.productId)) : null,
  });
}

function selectArchiveCard(value) {
  const productId = Number(value) || null;
  if (productId && !archiveProducts.value.some((product) => Number(product.productArchiveId) === productId)) return;
  select({ ...selectedScope.value, productId });
}

function selectCustomCard(value) {
  const context = customCards.value;
  if (!context) return;
  if (!value) {
    if (context.directoryScope) select(context.directoryScope);
    return;
  }
  if (context.products.some((product) => Number(product.customProductId) === Number(value))) {
    select({ source: "custom", treeId: Number(selectedScope.value.treeId), nodeId: Number(value) });
  }
}

async function loadRoots() {
  const revision = ++loadRevision;
  loading.value = true;
  const results = await Promise.allSettled([
    listCustomProductTrees(props.productType ? { productType: props.productType } : {}),
    catalog.load(),
  ]);
  if (!mounted || revision !== loadRevision) return;
  if (results[0].status === "fulfilled") roots.value = results[0].value.filter((tree) => tree.active !== false);
  loadError.value = results.some((result) => result.status === "rejected")
    ? "部分产品目录加载失败，可重试或选择已加载目录。" : "";
  loading.value = false;
}

async function loadTree(id) {
  const treeId = Number(id);
  if (loadingTrees.value.has(treeId)) return;
  loadingTrees.value = new Set([...loadingTrees.value, treeId]);
  treeErrors.value = new Map(treeErrors.value);
  treeErrors.value.delete(treeId);
  try {
    const tree = await getCustomProductTree(treeId);
    if (mounted) details.value = new Map(details.value).set(treeId, tree);
  } catch (error) {
    if (mounted) treeErrors.value = new Map(treeErrors.value).set(treeId, toErrorMessage(error));
  } finally {
    if (mounted) loadingTrees.value = new Set([...loadingTrees.value].filter((value) => value !== treeId));
  }
}

onMounted(() => {
  void loadRoots();
});
watch(() => selectedScope.value.source === "custom" ? Number(selectedScope.value.treeId) : null, (treeId) => {
  if (treeId && !details.value.has(treeId)) void loadTree(treeId);
}, { immediate: true });
onBeforeUnmount(() => { mounted = false; });
</script>

<template>
  <fieldset class="product-ownership-picker" :disabled="disabled" :inert="disabled || undefined">
    <legend>选择产品域、目录或产品</legend>
    <RequirementProductDirectoryFilter
      :items="items"
      mode="ownership"
      :selected-key="productDirectoryScopeKey(selectedScope)"
      :fallback-label="currentLabel"
      :loading="loading"
      :error="loadError"
      @select="select"
      @expand-tree="loadTree"
      @retry-tree="loadTree"
      @retry-roots="loadRoots"
    />
    <RequirementProductCardPicker
      v-if="showArchiveCards"
      class="product-ownership-cards"
      :model-value="selectedScope.productId || ''"
      :products="archiveProducts"
      :selected-product="selectedProduct"
      :category-path="archiveCategoryPath"
      :disabled="disabled"
      :loading="catalog.loading.value"
      :error="catalog.error.value"
      preserve-options-on-state
      @change="selectArchiveCard"
      @retry="loadRoots"
    />
    <ProductCatalogCardPicker
      v-if="customCards"
      :key="customCards.contextKey"
      class="product-ownership-cards"
      :model-value="customCards.selectedProductId || ''"
      :products="customCards.products"
      :selected-product="customCards.selectedProduct"
      id-field="customProductId"
      identity-label="内部编码"
      :context-key="customCards.contextKey"
      label="具体产品（可选）"
      search-aria-label="搜索当前目录下的产品"
      search-placeholder="搜索产品、型号或内部编码"
      choice-legend="选择具体产品或当前目录共同需求"
      :empty-choice-title="customCards.directoryScope ? '当前目录' : ''"
      :empty-choice-description="customCards.pathLabel"
      empty-choice-aria-label="当前目录共同需求"
      empty-text="当前目录下暂无有效产品。"
      :disabled="disabled"
      :loading="customCardsLoading"
      :error="customCardsError"
      preserve-options-on-state
      @change="selectCustomCard"
      @retry="loadTree(selectedScope.treeId)"
    />
  </fieldset>
</template>

<style scoped>
.product-ownership-picker { min-width: 0; margin: 0; padding: 0; border: 0; }
legend { margin-bottom: 8px; color: var(--mj-text-body, #475569); font-size: 12px; font-weight: 650; }
.product-ownership-picker :deep(.product-directory-menu) { position: relative; top: auto; width: 100%; box-sizing: border-box; margin-top: 6px; max-height: min(360px, 45dvh); }
.product-ownership-cards { margin-top: 12px; }
</style>
