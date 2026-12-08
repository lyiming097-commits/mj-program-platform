<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import * as catalogApi from "@/api/dev-management";
import RequirementProductDirectoryFilter from "./RequirementProductDirectoryFilter.vue";
import { buildProductDirectoryPickerItems, productDirectoryScopeKey } from "./requirement-product-directory-filter.js";

const props = defineProps({
  tree: { type: Object, required: true },
  product: { type: Object, required: true },
  parentId: { type: [Number, String], default: null },
  disabled: { type: Boolean, default: false },
});
const emit = defineEmits(["change"]);
const roots = ref([]);
const details = ref(new Map([[Number(props.tree.id), props.tree]]));
const loading = ref(false);
const error = ref("");
const loadingTrees = ref(new Set());
const treeErrors = ref(new Map());
const requests = new Map();
let alive = true;
let rootsSequence = 0;

const currentDirectory = computed(() => [props.product.treeName || props.tree.name, ...(props.product.path || [])
  .filter((node) => Number(node.id) !== Number(props.product.id)).map((node) => node.name)].filter(Boolean).join(" / "));
const selectedScope = computed(() => {
  for (const [treeId, tree] of details.value) {
    if ((tree.nodes || []).some((node) => Number(node.id) === Number(props.parentId))) {
      return { source: "custom", treeId, nodeId: Number(props.parentId) };
    }
  }
  return { source: "custom", treeId: Number(props.tree.id), nodeId: Number(props.parentId) };
});
const items = computed(() => {
  const directories = new Map([...details.value].map(([id, tree]) => [id, {
    ...tree,
    nodes: (tree.nodes || []).filter((node) => node.kind !== "product"
      && node.active !== false && node.effectiveActive !== false),
  }]));
  return buildProductDirectoryPickerItems({
    customTrees: roots.value,
    customTreeDetails: directories,
    loadingTreeIds: loadingTrees.value,
    treeErrors: treeErrors.value,
  }).filter((item) => item.scope.source === "custom");
});

async function loadRoots() {
  const sequence = ++rootsSequence;
  loading.value = true;
  error.value = "";
  try {
    const trees = await catalogApi.listCustomProductTrees({ productType: "software" });
    if (!alive || sequence !== rootsSequence) return;
    roots.value = trees.filter((tree) => tree.productType === "software" && tree.active !== false);
  } catch (requestError) {
    if (alive && sequence === rootsSequence) error.value = catalogApi.toErrorMessage(requestError, "软件目录加载失败，请重试");
  } finally {
    if (alive && sequence === rootsSequence) loading.value = false;
  }
}

function loadTree(value) {
  const id = Number(value);
  if (requests.has(id)) return requests.get(id);
  loadingTrees.value = new Set([...loadingTrees.value, id]);
  treeErrors.value = new Map(treeErrors.value);
  treeErrors.value.delete(id);
  const request = (async () => {
    try {
      const tree = await catalogApi.getCustomProductTree(id);
      if (!alive) return;
      if (tree.productType !== "software" || tree.active === false) throw new Error("目标软件目录树已停用或类型已变化");
      details.value = new Map(details.value).set(id, tree);
    } catch (requestError) {
      if (alive) treeErrors.value = new Map(treeErrors.value).set(id, catalogApi.toErrorMessage(requestError, "目录加载失败，请重试"));
    } finally {
      if (alive) loadingTrees.value = new Set([...loadingTrees.value].filter((key) => key !== id));
      requests.delete(id);
    }
  })();
  requests.set(id, request);
  return request;
}

function select(scope) {
  if (props.disabled || props.tree.active === false) return;
  const tree = details.value.get(Number(scope.treeId));
  const node = tree?.nodes?.find((entry) => Number(entry.id) === Number(scope.nodeId));
  if (!tree || tree.active === false || tree.productType !== "software" || !node
    || !["domain", "directory"].includes(node.kind) || node.active === false || node.effectiveActive === false) return;
  emit("change", Number(node.id));
}
onMounted(loadRoots);
onBeforeUnmount(() => { alive = false; rootsSequence += 1; });
</script>

<template>
  <section class="custom-product-form-section software-product-parent-card" aria-label="归属目录" data-software-product-directory-card>
    <header class="custom-product-form-section-head"><h3>归属目录</h3></header>
    <div class="custom-product-form-field">
      <span>当前目录</span>
      <div class="custom-product-form-readonly software-product-current-directory">{{ currentDirectory }}</div>
    </div>
    <fieldset class="software-product-parent-field" :disabled="disabled || tree.active === false" :inert="disabled || tree.active === false || undefined">
      <legend>目标目录</legend>
      <RequirementProductDirectoryFilter
        :items="items"
        mode="parent"
        :selected-key="productDirectoryScopeKey(selectedScope)"
        :fallback-label="currentDirectory"
        :loading="loading"
        :error="error"
        @select="select"
        @expand-tree="loadTree"
        @retry-tree="loadTree"
        @retry-roots="loadRoots"
      />
    </fieldset>
    <p class="software-product-directory-hint">{{ tree.active === false ? '当前目录树已停用，恢复后可更改归属。' : '可选择当前或其他软件目录树中的产品域、目录，保存后生效。' }}</p>
  </section>
</template>

<style scoped>
.software-product-current-directory { overflow-wrap: anywhere; }
.software-product-parent-field { min-width: 0; margin: 12px 0 0; padding: 0; border: 0; }
.software-product-parent-field legend { margin-bottom: 6px; padding: 0; color: var(--mj-text-body, #475569); font-size: 11px; font-weight: 750; }
.software-product-parent-field :deep(.product-directory-menu) { position: relative; top: auto; width: 100%; box-sizing: border-box; margin-top: 6px; max-height: min(300px, 40dvh); }
.software-product-directory-hint { margin: 8px 0 0; color: var(--mj-text-muted, #64748b); font-size: 11px; line-height: 1.6; }
</style>
