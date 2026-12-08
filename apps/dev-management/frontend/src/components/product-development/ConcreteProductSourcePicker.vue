<script setup>
import { computed, onMounted, ref, watch } from "vue";

import {
  getCustomProductTree,
  listCustomProductTrees,
  toErrorMessage,
} from "@/api/dev-management";
import { useSharedProductCatalog } from "@/data/useSharedProductCatalog";
import {
  buildProductCategoryAOptions,
  buildProductCategoryBOptions,
  buildProductDomainOptions,
  nextProductScope,
  productCategoryAPathValue,
  productCategoryBPathValue,
  requirementCoversProduct,
} from "@/data/product-catalog-selection";
import {
  buildCustomProductHierarchy,
  customDirectoryPathIds,
} from "./concrete-product-hierarchy";
import ProductCatalogCardPicker from "./ProductCatalogCardPicker.vue";
import ProductFilterSelect from "./ProductFilterSelect.vue";

const props = defineProps({
  value: { type: Object, default: null },
  disabled: { type: Boolean, default: false },
  allowEmpty: { type: Boolean, default: true },
  label: { type: String, default: "所属产品" },
  requirementScope: { type: Object, default: null },
  hierarchical: { type: Boolean, default: false },
});
const emit = defineEmits(["change"]);

const loading = ref(false);
const error = ref("");
const productCatalog = useSharedProductCatalog();
const archiveProducts = productCatalog.items;
const customTrees = ref([]);
const customTree = ref(null);
const selectedTreeId = ref(null);
const sourceMode = ref("none");
const archiveHierarchyScope = ref(emptyArchiveScope());
const customHierarchyPath = ref([]);
let customTreeRequest = null;
let customTreeRequestRevision = 0;
const requiredSource = computed(() => (
  props.requirementScope?.productSource === "custom" ? "custom"
    : props.requirementScope ? "archive" : ""
));

function modeOf(value) {
  if (value?.productSource === "custom") return "custom";
  if (value?.productSource === "archive" || Number(value?.productArchiveId)) return "archive";
  return "none";
}

function emptyArchiveScope() {
  return {
    productArchiveId: null,
    productDomain: "",
    productCategoryA: "",
    productCategoryB: "",
    product: "",
    productKingdeeCode: "",
  };
}

function archiveScopeOf(value) {
  if (modeOf(value) !== "archive") return emptyArchiveScope();
  return {
    productArchiveId: Number(value?.productArchiveId) || null,
    productDomain: String(value?.productDomain || ""),
    productCategoryA: String(value?.productCategoryA || ""),
    productCategoryB: String(value?.productCategoryB || ""),
    product: String(value?.product || ""),
    productKingdeeCode: String(value?.productKingdeeCode || ""),
  };
}

function clearedSelection(productSource, customTreeId = null) {
  return {
    productSource,
    productArchiveId: null,
    customTreeId: productSource === "custom" ? Number(customTreeId) || null : null,
    customProductId: null,
    customProduct: null,
    productPath: [],
    productDomain: "",
    productCategoryA: "",
    productCategoryB: "",
    product: "",
    productKingdeeCode: "",
  };
}

function customCard(node) {
  return {
    ...node,
    productSource: "custom",
    customTreeId: Number(node.treeId),
    customProductId: Number(node.id),
    name: node.name,
    abbr: node.abbreviation,
    kingdeeCode: node.internalCode,
    isActive: node.effectiveActive !== false,
    isHistorical: node.effectiveActive === false,
    hasCoverImage: node.hasCover === true,
  };
}

const treeOptions = computed(() => customTrees.value
  .filter((tree) => (
    !props.requirementScope
    || props.requirementScope.productSource !== "custom"
    || Number(tree.id) === Number(props.requirementScope.customTreeId)
  ))
  .map((tree) => ({ value: String(tree.id), label: tree.name })));
const selectableArchiveProducts = computed(() => archiveProducts.value.filter((product) => (
  !props.requirementScope || requirementCoversProduct(props.requirementScope, {
    ...product,
    productSource: "archive",
  })
)));
const archiveDomainOptions = computed(() => buildProductDomainOptions(
  selectableArchiveProducts.value,
  archiveHierarchyScope.value,
));
const archiveCategoryAOptions = computed(() => buildProductCategoryAOptions(
  selectableArchiveProducts.value,
  {
    productDomain: archiveHierarchyScope.value.productDomain,
    snapshot: archiveHierarchyScope.value,
  },
));
const archiveCategoryBOptions = computed(() => buildProductCategoryBOptions(
  selectableArchiveProducts.value,
  {
    productDomain: archiveHierarchyScope.value.productDomain,
    productCategoryA: archiveHierarchyScope.value.productCategoryA,
    snapshot: archiveHierarchyScope.value,
  },
));
const archiveHierarchyProducts = computed(() => selectableArchiveProducts.value.filter((product) => (
  String(product.productDomain || "") === archiveHierarchyScope.value.productDomain
  && String(product.categoryA || "") === archiveHierarchyScope.value.productCategoryA
  && String(product.categoryB || "") === archiveHierarchyScope.value.productCategoryB
)));
const archiveHierarchyReady = computed(() => Boolean(
  archiveHierarchyScope.value.productDomain
  && archiveHierarchyScope.value.productCategoryA
  && archiveHierarchyScope.value.productCategoryB
));
const archiveHierarchyContextKey = computed(() => [
  archiveHierarchyScope.value.productDomain,
  archiveHierarchyScope.value.productCategoryA,
  archiveHierarchyScope.value.productCategoryB,
].join("/"));
const customProducts = computed(() => (customTree.value?.nodes || [])
  .filter((node) => node.kind === "product" && node.effectiveActive)
  .map(customCard)
  .filter((product) => !props.requirementScope || requirementCoversProduct(props.requirementScope, {
    ...product,
    productPath: (customTree.value?.nodes || []).find((node) => Number(node.id) === Number(product.customProductId))?.path || [],
  })));
const customHierarchy = computed(() => buildCustomProductHierarchy(
  customTree.value?.nodes || [],
  customHierarchyPath.value,
  { snapshotPath: selectedCustomTreeMatchesValue.value ? props.value?.productPath : [] },
));
const customHierarchyProducts = computed(() => customHierarchy.value.products
  .map(customCard)
  .filter((product) => !props.requirementScope || requirementCoversProduct(props.requirementScope, {
    ...product,
    productPath: (customTree.value?.nodes || []).find(
      (node) => Number(node.id) === Number(product.customProductId),
    )?.path || [],
  })));
const selectedArchiveProduct = computed(() => {
  const id = Number(props.value?.productArchiveId);
  return archiveProducts.value.find((item) => Number(item.productArchiveId) === id)
    || (id ? {
      productArchiveId: id,
      name: props.value?.product || "历史产品",
      kingdeeCode: props.value?.productKingdeeCode || "",
      productDomain: props.value?.productDomain || "",
      categoryA: props.value?.productCategoryA || "",
      categoryB: props.value?.productCategoryB || "",
      isHistorical: true,
      isActive: props.value?.productIsActive,
    } : null);
});
const archiveSelectionMatchesHierarchy = computed(() => (
  modeOf(props.value) === "archive"
  && archiveHierarchyReady.value
  && String(props.value?.productDomain || "") === archiveHierarchyScope.value.productDomain
  && String(props.value?.productCategoryA || "") === archiveHierarchyScope.value.productCategoryA
  && String(props.value?.productCategoryB || "") === archiveHierarchyScope.value.productCategoryB
));
const hierarchicalSelectedArchiveProduct = computed(() => (
  archiveSelectionMatchesHierarchy.value ? selectedArchiveProduct.value : null
));
const selectedCustomTreeMatchesValue = computed(() => (
  props.value?.productSource === "custom"
  && Number(props.value?.customTreeId) === Number(selectedTreeId.value)
));
const selectedCustomProduct = computed(() => {
  if (!selectedCustomTreeMatchesValue.value) return null;
  const id = Number(props.value?.customProductId);
  const current = customProducts.value.find((item) => Number(item.customProductId) === id);
  if (current) return current;
  if (!id) return null;
  const snapshot = props.value?.customProduct || {};
  return {
    ...snapshot,
    productSource: "custom",
    customProductId: id,
    customTreeId: Number(props.value?.customTreeId) || null,
    name: snapshot.name || props.value?.product || "历史自定义产品",
    abbr: snapshot.abbr || snapshot.abbreviation || "",
    kingdeeCode: snapshot.kingdeeCode || snapshot.internalCode || props.value?.productKingdeeCode || "",
    isHistorical: true,
    isActive: false,
    hasCoverImage: snapshot.hasCoverImage === true || snapshot.hasCover === true,
  };
});
const selectedCustomDirectoryPath = computed(() => customDirectoryPathIds(
  props.value,
  customTree.value?.nodes || [],
));
const customSelectionMatchesHierarchy = computed(() => (
  selectedCustomTreeMatchesValue.value
  && selectedCustomDirectoryPath.value.length === customHierarchy.value.pathIds.length
  && selectedCustomDirectoryPath.value.every((id, index) => id === customHierarchy.value.pathIds[index])
));
const hierarchicalSelectedCustomProduct = computed(() => (
  customSelectionMatchesHierarchy.value ? selectedCustomProduct.value : null
));
const customHierarchyShowsProducts = computed(() => {
  const pendingLevel = customHierarchy.value.levels.at(-1);
  return customHierarchyProducts.value.length > 0
    || Boolean(hierarchicalSelectedCustomProduct.value)
    || !pendingLevel
    || Boolean(pendingLevel.value);
});
const customHierarchyContextKey = computed(() => (
  `${selectedTreeId.value || ""}:${customHierarchy.value.pathIds.join("/")}`
));

async function loadOptions() {
  loading.value = true;
  error.value = "";
  const [archiveResult, treeResult] = await Promise.allSettled([
    productCatalog.load(),
    listCustomProductTrees(),
  ]);
  if (treeResult.status === "fulfilled") customTrees.value = treeResult.value;
  const failures = [archiveResult, treeResult].filter((item) => item.status === "rejected");
  if (failures.length === 2) error.value = toErrorMessage(failures[0].reason, "产品数据加载失败");
  loading.value = false;
  if (sourceMode.value === "custom" && selectedTreeId.value) await loadCustomTree(selectedTreeId.value);
}

async function loadCustomTree(treeId) {
  const id = Number(treeId);
  if (id && customTreeRequest?.id === id) return customTreeRequest.promise;
  const revision = ++customTreeRequestRevision;
  customTree.value = null;
  selectedTreeId.value = id || null;
  if (!id) {
    loading.value = false;
    return;
  }
  loading.value = true;
  error.value = "";
  const promise = (async () => {
    try {
      const tree = await getCustomProductTree(id);
      if (revision === customTreeRequestRevision) {
        customTree.value = tree;
        if (props.hierarchical && selectedCustomTreeMatchesValue.value) {
          customHierarchyPath.value = customDirectoryPathIds(props.value, tree.nodes || []);
        }
      }
    } catch (requestError) {
      if (revision === customTreeRequestRevision) {
        error.value = toErrorMessage(requestError, "自定义产品树加载失败");
      }
    } finally {
      if (revision === customTreeRequestRevision) loading.value = false;
      if (customTreeRequest?.revision === revision) customTreeRequest = null;
    }
  })();
  customTreeRequest = { id, revision, promise };
  return promise;
}

function changeMode(mode) {
  if (props.disabled || (requiredSource.value && mode !== requiredSource.value) || sourceMode.value === mode) return;
  sourceMode.value = mode;
  if (mode === "none") {
    emit("change", clearedSelection(null));
    return;
  }
  if (props.hierarchical) {
    if (mode === "archive") {
      archiveHierarchyScope.value = modeOf(props.value) === "archive"
        ? archiveScopeOf(props.value)
        : emptyArchiveScope();
      customHierarchyPath.value = [];
      return;
    }
    archiveHierarchyScope.value = emptyArchiveScope();
    const treeId = modeOf(props.value) === "custom"
      ? Number(props.value?.customTreeId) || null
      : Number(props.requirementScope?.customTreeId) || null;
    customHierarchyPath.value = modeOf(props.value) === "custom"
      ? customDirectoryPathIds(props.value, customTree.value?.nodes || [])
      : [];
    void loadCustomTree(treeId);
    return;
  }
  if (mode === "archive") {
    emit("change", clearedSelection("archive"));
    return;
  }
  const treeId = Number(props.requirementScope?.customTreeId || selectedTreeId.value) || null;
  emit("change", clearedSelection("custom", treeId));
  if (treeId) {
    void loadCustomTree(treeId);
  }
}

async function changeCustomTree(treeId) {
  const id = Number(treeId) || null;
  customHierarchyPath.value = [];
  if (!props.hierarchical) emit("change", clearedSelection("custom", id));
  await loadCustomTree(id);
}

function changeArchiveHierarchy(level, value) {
  archiveHierarchyScope.value = nextProductScope(
    archiveHierarchyScope.value,
    level,
    value,
    selectableArchiveProducts.value,
  );
}

function changeCustomHierarchyLevel(index, value) {
  const id = Number(value) || null;
  customHierarchyPath.value = [
    ...customHierarchy.value.pathIds.slice(0, index),
    ...(id ? [id] : []),
  ];
}

function selectArchive(value) {
  const choices = props.hierarchical ? archiveHierarchyProducts.value : selectableArchiveProducts.value;
  const product = choices.find((item) => Number(item.productArchiveId) === Number(value));
  if (!product) return;
  emit("change", {
    productSource: "archive",
    productArchiveId: Number(product.productArchiveId),
    customTreeId: null,
    customProductId: null,
    customProduct: null,
    productPath: [
      { kind: "productDomain", name: product.productDomain },
      { kind: "categoryA", name: product.categoryA },
      { kind: "categoryB", name: product.categoryB },
      { kind: "product", name: product.name },
    ],
    productDomain: product.productDomain,
    productCategoryA: product.categoryA,
    productCategoryB: product.categoryB,
    product: product.name,
    productKingdeeCode: product.kingdeeCode,
  });
}

function selectCustom(value) {
  const node = (customTree.value?.nodes || []).find((item) => Number(item.id) === Number(value));
  if (!node || node.kind !== "product" || node.effectiveActive === false) return;
  if (
    props.hierarchical
    && !customHierarchyProducts.value.some((product) => Number(product.customProductId) === Number(value))
  ) return;
  emit("change", {
    productSource: "custom",
    productArchiveId: null,
    customTreeId: Number(node.treeId),
    customProductId: Number(node.id),
    customProduct: customCard(node),
    productPath: node.path || [],
    productDomain: "",
    productCategoryA: "",
    productCategoryB: "",
    product: node.name,
    productKingdeeCode: node.internalCode || "",
  });
}

watch(() => [
  props.value?.productSource,
  props.value?.productArchiveId,
  props.value?.customTreeId,
  props.value?.customProductId,
  props.value?.productDomain,
  props.value?.productCategoryA,
  props.value?.productCategoryB,
  props.value?.productPath,
], () => {
  const valueMode = modeOf(props.value);
  sourceMode.value = valueMode === "none" && requiredSource.value
    ? requiredSource.value
    : valueMode;
  if (props.hierarchical) {
    archiveHierarchyScope.value = valueMode === "archive"
      ? archiveScopeOf(props.value)
      : emptyArchiveScope();
    customHierarchyPath.value = valueMode === "custom"
      ? customDirectoryPathIds(props.value, customTree.value?.nodes || [])
      : [];
  }
  const treeId = Number(props.value?.customTreeId || props.requirementScope?.customTreeId) || null;
  if (treeId && treeId !== selectedTreeId.value) void loadCustomTree(treeId);
}, { immediate: true });

onMounted(loadOptions);
</script>

<template>
  <section class="concrete-product-picker" :aria-label="label" :aria-busy="loading">
    <div class="concrete-product-source" role="group" :aria-label="`${label}来源`">
      <button v-if="allowEmpty && !requiredSource" type="button" :class="{ active: sourceMode === 'none' }" :aria-pressed="sourceMode === 'none'" :disabled="disabled" @click="changeMode('none')">不关联产品</button>
      <button v-if="!requiredSource || requiredSource === 'archive'" type="button" :class="{ active: sourceMode === 'archive' }" :aria-pressed="sourceMode === 'archive'" :disabled="disabled" @click="changeMode('archive')">产品档案</button>
      <button v-if="!requiredSource || requiredSource === 'custom'" type="button" :class="{ active: sourceMode === 'custom' }" :aria-pressed="sourceMode === 'custom'" :disabled="disabled" @click="changeMode('custom')">自定义产品树</button>
    </div>

    <div v-if="error" class="concrete-product-error" role="alert">
      <span>{{ error }}</span><button type="button" :disabled="disabled || loading" @click="loadOptions">重试</button>
    </div>

    <template v-if="sourceMode === 'archive'">
      <div v-if="hierarchical" class="concrete-product-hierarchy-fields" aria-label="产品档案分类路径">
        <div class="concrete-product-hierarchy-field">
          <span>产品域</span>
          <ProductFilterSelect
            :model-value="archiveHierarchyScope.productDomain"
            :options="archiveDomainOptions"
            clear-value=""
            :disabled="disabled || loading || Boolean(error)"
            placeholder="请选择产品域"
            search-placeholder="搜索产品域"
            aria-label="选择项目产品域"
            control-height="35px"
            teleport-menu
            @change="changeArchiveHierarchy('domain', $event)"
          />
        </div>
        <div class="concrete-product-hierarchy-field">
          <span>二级分类</span>
          <ProductFilterSelect
            :model-value="productCategoryAPathValue(archiveHierarchyScope)"
            :options="archiveCategoryAOptions"
            clear-value=""
            :disabled="disabled || loading || Boolean(error) || !archiveHierarchyScope.productDomain"
            placeholder="请选择二级分类"
            search-placeholder="搜索产品域或二级分类"
            aria-label="选择项目产品二级分类"
            control-height="35px"
            menu-width="360px"
            teleport-menu
            @change="changeArchiveHierarchy('categoryA', $event)"
          />
        </div>
        <div class="concrete-product-hierarchy-field">
          <span>产品分类</span>
          <ProductFilterSelect
            :model-value="productCategoryBPathValue(archiveHierarchyScope)"
            :options="archiveCategoryBOptions"
            clear-value=""
            :disabled="disabled || loading || Boolean(error) || !archiveHierarchyScope.productCategoryA"
            placeholder="请选择产品分类"
            search-placeholder="搜索完整分类路径"
            aria-label="选择项目产品分类"
            control-height="35px"
            menu-width="420px"
            teleport-menu
            @change="changeArchiveHierarchy('categoryB', $event)"
          />
        </div>
      </div>
      <ProductCatalogCardPicker
        v-if="!hierarchical || archiveHierarchyReady"
        :model-value="hierarchical ? (archiveSelectionMatchesHierarchy ? value?.productArchiveId || '' : '') : value?.productArchiveId || ''"
        :products="hierarchical ? archiveHierarchyProducts : selectableArchiveProducts"
        :selected-product="hierarchical ? hierarchicalSelectedArchiveProduct : selectedArchiveProduct"
        :disabled="disabled"
        :loading="loading"
        :error="error"
        :context-key="hierarchical ? archiveHierarchyContextKey : ''"
        :label="hierarchical ? `${label} · ${archiveHierarchyContextKey}` : `${label} · 产品档案`"
        choice-legend="选择产品档案产品"
        empty-text="当前产品分类下暂无可用产品"
        preserve-options-on-state
        @change="selectArchive"
        @retry="loadOptions"
      />
    </template>

    <template v-else-if="sourceMode === 'custom'">
      <div class="concrete-product-tree-field">
        <span>自定义产品树</span>
        <ProductFilterSelect
          :model-value="selectedTreeId ? String(selectedTreeId) : ''"
          :options="treeOptions"
          clear-value=""
          :disabled="disabled || loading"
          placeholder="请选择产品树"
          search-placeholder="搜索产品树"
          aria-label="选择自定义产品树"
          control-height="35px"
          teleport-menu
          @change="changeCustomTree"
        />
      </div>
      <div
        v-if="hierarchical && selectedTreeId && customHierarchy.levels.length"
        class="concrete-product-hierarchy-fields"
        aria-label="自定义产品目录路径"
      >
        <div
          v-for="level in customHierarchy.levels"
          :key="`${selectedTreeId}:${level.index}:${level.parentId ?? 'root'}`"
          class="concrete-product-hierarchy-field"
        >
          <span>{{ level.label }}</span>
          <ProductFilterSelect
            :model-value="level.value"
            :options="level.options"
            clear-value=""
            :disabled="disabled || loading || Boolean(error)"
            :placeholder="`请选择${level.label}`"
            :search-placeholder="`搜索${level.label}或完整路径`"
            :aria-label="`选择项目自定义产品${level.label}`"
            control-height="35px"
            menu-width="420px"
            teleport-menu
            @change="changeCustomHierarchyLevel(level.index, $event)"
          />
        </div>
      </div>
      <ProductCatalogCardPicker
        v-if="selectedTreeId && (!hierarchical || customHierarchyShowsProducts)"
        :model-value="hierarchical ? (customSelectionMatchesHierarchy ? value?.customProductId || '' : '') : (selectedCustomTreeMatchesValue ? value?.customProductId || '' : '')"
        :products="hierarchical ? customHierarchyProducts : customProducts"
        :selected-product="hierarchical ? hierarchicalSelectedCustomProduct : selectedCustomProduct"
        id-field="customProductId"
        identity-label="内部编码"
        :disabled="disabled"
        :loading="loading"
        :error="error"
        :context-key="hierarchical ? customHierarchyContextKey : String(selectedTreeId)"
        :label="hierarchical ? `${label} · 当前目录` : `${label} · ${customTree?.name || '自定义产品树'}`"
        choice-legend="选择自定义具体产品"
        :empty-text="hierarchical ? '当前目录下暂无可用的具体产品' : '当前树暂无可用的具体产品'"
        preserve-options-on-state
        @change="selectCustom"
        @retry="loadCustomTree(selectedTreeId)"
      />
    </template>
  </section>
</template>

<style scoped>
.concrete-product-picker { display: grid; min-width: 0; grid-column: 1 / -1; gap: 11px; }
.concrete-product-source { display: inline-grid; width: fit-content; max-width: 100%; grid-auto-flow: column; grid-auto-columns: minmax(104px, 1fr); border: 1px solid #cfd5de; border-radius: 6px; background: #f6f7f9; padding: 2px; }
.concrete-product-source button { min-height: 31px; border: 0; border-radius: 4px; background: transparent; padding: 0 10px; color: #647084; font-size: 10px; font-weight: 750; white-space: nowrap; cursor: pointer; }
.concrete-product-source button.active { background: #fff; color: #002fa7; box-shadow: 0 1px 3px rgb(15 23 42 / 12%); }
.concrete-product-source button:focus-visible { outline: 2px solid #002fa7; outline-offset: 1px; }
.concrete-product-source button:disabled { cursor: not-allowed; opacity: .55; }
.concrete-product-tree-field { display: grid; gap: 6px; }
.concrete-product-tree-field > span { color: #475569; font-size: 11px; font-weight: 750; }
.concrete-product-hierarchy-fields { display: grid; min-width: 0; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px; }
.concrete-product-hierarchy-field { display: grid; min-width: 0; align-content: start; gap: 6px; }
.concrete-product-hierarchy-field > span { color: #475569; font-size: 11px; font-weight: 750; }
.concrete-product-error { display: flex; align-items: center; justify-content: space-between; gap: 8px; border: 1px solid #f2c7cc; border-radius: 5px; background: #fff7f8; padding: 8px 10px; color: #9b3542; font-size: 10px; }
.concrete-product-error button { border: 1px solid currentColor; border-radius: 4px; background: #fff; padding: 4px 8px; color: inherit; cursor: pointer; }
</style>
