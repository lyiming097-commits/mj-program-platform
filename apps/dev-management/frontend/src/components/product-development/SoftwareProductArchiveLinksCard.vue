<script setup>
import { computed, onMounted } from "vue";
import { useSharedProductCatalog } from "@/data/useSharedProductCatalog";
import RequirementProductDirectoryFilter from "./RequirementProductDirectoryFilter.vue";
import ProductCatalogCardFrame from "./ProductCatalogCardFrame.vue";
import { buildRequirementProductTree } from "./requirement-product-tree";
import { buildProductDirectoryPickerItems, productDirectoryScopeKey } from "./requirement-product-directory-filter";
import { archiveLinkFromSelection, archiveLinkKey, archiveLinkPath, archiveLinkProduct } from "./software-product-archive";

const props = defineProps({ modelValue: { type: Array, default: () => [] }, disabled: Boolean });
const emit = defineEmits(["update:modelValue"]);
const catalog = useSharedProductCatalog();
const items = computed(() => buildProductDirectoryPickerItems({
  archiveTree: buildRequirementProductTree([], catalog.items.value, catalog.taxonomy.value),
}));
const selectedKeys = computed(() => props.modelValue.map((link) => productDirectoryScopeKey({ source: "archive", domain: link.productDomain, categoryA: link.productCategoryA, categoryB: link.productCategoryB, productId: link.productArchiveId })));
const linkedEntries = computed(() => props.modelValue.map((link) => {
  const product = archiveLinkProduct(link, catalog.items.value, { loaded: catalog.loaded.value });
  const path = product ? archiveLinkPath({
    productDomain: product.productDomain, productCategoryA: product.categoryA,
    productCategoryB: product.categoryB, product: product.name,
  }) : archiveLinkPath(link);
  return { link, key: archiveLinkKey(link), product, path };
}));
function productStatus(product) {
  if (product.isHistorical) return "已失效";
  if (product.lifecycle) return product.lifecycle;
  if (!catalog.loaded.value) return catalog.loading.value ? "加载中" : "信息暂不可用";
  return "有效";
}
function remove(link) {
  if (props.disabled) return;
  emit("update:modelValue", props.modelValue.filter((item) => archiveLinkKey(item) !== archiveLinkKey(link)));
}
function add(scope) {
  if (props.disabled) return;
  const link = archiveLinkFromSelection(scope, catalog.items.value);
  if (!link) return;
  const selected = props.modelValue.some((item) => archiveLinkKey(item) === archiveLinkKey(link));
  emit("update:modelValue", selected ? props.modelValue.filter((item) => archiveLinkKey(item) !== archiveLinkKey(link)) : [...props.modelValue, link]);
}
async function load() { try { await catalog.load(); } catch { /* The shared loader exposes its error for retry. */ } }
onMounted(load);
</script>

<template>
  <section class="custom-product-form-section archive-links-section" aria-label="关联产品档案" :inert="disabled || undefined" data-software-product-archive-links>
    <header class="custom-product-form-section-head"><h3>关联产品档案</h3></header>
    <p class="archive-links-hint">可关联多个目录和产品。仅显示所选目录或产品的直属需求，不包含下级需求，原需求归属不变。</p>
    <RequirementProductDirectoryFilter :items="items" mode="ownership" multiple :selected-keys="selectedKeys" selected-key="" fallback-label="添加产品档案目录或产品"
      :loading="catalog.loading.value" :error="catalog.error.value" @select="add" @retry-roots="load" />
    <ul v-if="modelValue.length" class="archive-links-list" aria-label="已关联的产品档案范围">
      <li v-for="entry in linkedEntries" :key="entry.key" :class="entry.product ? 'archive-links-product' : 'archive-links-directory'"
        :data-archive-linked-product-id="entry.product?.productArchiveId">
        <template v-if="entry.product">
          <ProductCatalogCardFrame :product="entry.product" :status="productStatus(entry.product)">
            <template #action>
              <button type="button" class="archive-links-product-remove" :aria-label="`移除关联：${entry.path}`" :disabled="disabled"
                @click="remove(entry.link)">移除</button>
            </template>
          </ProductCatalogCardFrame>
          <p class="archive-links-product-path">{{ entry.path }}<small v-if="entry.product.isHistorical">（已失效，保留历史关联）</small></p>
        </template>
        <template v-else>
          <span>{{ entry.path }}<small v-if="entry.link.available === false">（已失效，保留历史关联）</small></span>
          <button type="button" class="custom-product-form-button custom-product-form-button--quiet" :aria-label="`移除关联：${entry.path}`" :disabled="disabled"
            @click="remove(entry.link)">移除</button>
        </template>
      </li>
    </ul>
    <p v-else class="archive-links-hint">未关联产品档案</p>
  </section>
</template>

<style scoped>
.archive-links-hint { margin: 0; color: var(--mj-text-muted, #64748b); font-size: 12px; line-height: 18px; }
.archive-links-section { --archive-link-card-min-width: 260px; --product-card-action-height: 34px; }
.archive-links-list { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, var(--archive-link-card-min-width)), 1fr)); align-items: start; gap: 8px; margin: 0; padding: 0; list-style: none; }
.archive-links-directory { display: flex; min-width: 0; grid-column: 1 / -1; align-items: center; gap: 8px; }
.archive-links-directory > span { min-width: 0; flex: 1; overflow-wrap: anywhere; font-size: 12px; line-height: 18px; }
.archive-links-product { display: grid; min-width: 0; gap: 6px; }
.archive-links-product-path { margin: 0; color: var(--mj-text-muted, #64748b); overflow-wrap: anywhere; font-size: 12px; line-height: 18px; }
.archive-links-product-remove { width: 100%; min-height: var(--product-card-action-height); border: 0; background: transparent; padding: 0; color: var(--product-card-accent); cursor: pointer; font: inherit; font-size: 12px; font-weight: 650; }
.archive-links-product-remove:hover:not(:disabled) { background: var(--custom-product-form-hover-surface); }
.archive-links-list small { color: var(--mj-text-muted, #64748b); }
</style>
