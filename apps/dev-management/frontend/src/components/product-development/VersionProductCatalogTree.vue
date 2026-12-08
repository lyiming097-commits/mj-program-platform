<script setup>
import { reactive } from "vue";
import { ChevronDown, ChevronRight } from "@lucide/vue";

import ProductCatalogCardSummary from "./ProductCatalogCardSummary.vue";
import {
  getVersionWorkspaceStorage,
  loadVersionCatalogExpansion,
  saveVersionCatalogExpansion,
} from "./version-workspace-state";

const props = defineProps({
  tree: { type: Array, default: () => [] },
  selectedProductId: { type: [String, Number], default: null },
});
const emit = defineEmits(["select-product"]);
const browserStorage = getVersionWorkspaceStorage(typeof window === "undefined" ? null : window);
const expanded = reactive(loadVersionCatalogExpansion(browserStorage));

function key(level, ...parts) {
  return JSON.stringify([level, ...parts]);
}

function isExpanded(level, ...parts) {
  return Boolean(expanded[key(level, ...parts)]);
}

function toggle(level, ...parts) {
  const nodeKey = key(level, ...parts);
  const nextExpanded = !expanded[nodeKey];
  if (nextExpanded) expanded[nodeKey] = true;
  else delete expanded[nodeKey];
  saveVersionCatalogExpansion(browserStorage, expanded);
}

function containsProduct(node) {
  if (Array.isArray(node.products)) {
    return node.products.some((product) => Number(product.productArchiveId) === Number(props.selectedProductId));
  }
  if (Array.isArray(node.categoriesB)) return node.categoriesB.some(containsProduct);
  if (Array.isArray(node.categoriesA)) return node.categoriesA.some(containsProduct);
  return false;
}

function productStatus(product) {
  if (product?.isHistorical) return "历史";
  return product?.lifecycle || (product?.isActive === false ? "已失效" : "有效");
}

</script>

<template>
  <nav v-if="tree.length" class="version-catalog-tree" aria-label="产品档案四级目录">
    <section v-for="domain in tree" :key="domain.name" class="version-catalog-section">
      <button type="button" class="version-catalog-node level-domain" :class="{ 'contains-active': containsProduct(domain) }" :aria-expanded="isExpanded('domain', domain.name)" @click="toggle('domain', domain.name)">
        <span class="toggle" aria-hidden="true"><ChevronDown v-if="isExpanded('domain', domain.name)" :size="15" /><ChevronRight v-else :size="15" /></span>
        <span><strong>{{ domain.name }}</strong><small>产品域 · {{ domain.productCount }} 个产品</small></span>
      </button>
      <div v-if="isExpanded('domain', domain.name)" class="version-catalog-children">
        <section v-for="categoryA in domain.categoriesA" :key="categoryA.name" class="version-catalog-section">
          <button type="button" class="version-catalog-node level-category-a" :class="{ 'contains-active': containsProduct(categoryA) }" :aria-expanded="isExpanded('categoryA', domain.name, categoryA.name)" @click="toggle('categoryA', domain.name, categoryA.name)">
            <span class="toggle" aria-hidden="true"><ChevronDown v-if="isExpanded('categoryA', domain.name, categoryA.name)" :size="15" /><ChevronRight v-else :size="15" /></span>
            <span><strong>{{ categoryA.name }}</strong><small>二级分类 · {{ categoryA.productCount }} 个产品</small></span>
          </button>
          <div v-if="isExpanded('categoryA', domain.name, categoryA.name)" class="version-catalog-children">
            <section v-for="categoryB in categoryA.categoriesB" :key="categoryB.name" class="version-catalog-section">
              <button type="button" class="version-catalog-node level-category-b" :class="{ 'contains-active': containsProduct(categoryB) }" :aria-expanded="isExpanded('categoryB', domain.name, categoryA.name, categoryB.name)" @click="toggle('categoryB', domain.name, categoryA.name, categoryB.name)">
                <span class="toggle" aria-hidden="true"><ChevronDown v-if="isExpanded('categoryB', domain.name, categoryA.name, categoryB.name)" :size="15" /><ChevronRight v-else :size="15" /></span>
                <span><strong>{{ categoryB.name }}</strong><small>产品分类 · {{ categoryB.productCount }} 个产品</small></span>
              </button>
              <div
                v-if="isExpanded('categoryB', domain.name, categoryA.name, categoryB.name)"
                class="version-catalog-children product-list"
              >
                <button
                  v-for="product in categoryB.products"
                  :key="product.productArchiveId"
                  type="button"
                  class="version-catalog-node level-product"
                  :class="{
                    active: Number(product.productArchiveId) === Number(selectedProductId),
                    inactive: !product.isActive,
                  }"
                  :aria-label="`选择产品：${product.abbr || product.name}；${product.model ? `型号 ${product.model}；` : ''}状态 ${productStatus(product)}；${product.versionCount == null ? '版本数待加载' : `${product.versionCount} 个版本`}`"
                  :data-ai-entity-id="product.productArchiveId"
                  data-ai-action="version.catalog.select-product"
                  :aria-pressed="Number(product.productArchiveId) === Number(selectedProductId)"
                  @click="emit('select-product', product)"
                >
                  <ProductCatalogCardSummary :product="product" show-status />
                  <span class="version-product-count"><strong>{{ product.versionCount ?? '—' }}</strong><small>版本</small></span>
                </button>
                <div v-if="!categoryB.products.length" class="version-catalog-empty-node">当前分类暂无产品</div>
              </div>
            </section>
          </div>
        </section>
      </div>
    </section>
  </nav>
  <div v-else class="version-catalog-empty">暂无产品档案或历史版本</div>
</template>

<style scoped>
.version-catalog-tree { --version-product-card-max-width: 248px; }
.version-catalog-tree, .version-catalog-section { display: grid; min-width: 0; gap: 4px; }
.version-catalog-children { display: grid; gap: 4px; border-left: 1px solid #dfe5ec; margin-left: 11px; padding-left: 10px; }
.version-catalog-node { display: grid; width: 100%; min-width: 0; min-height: 42px; grid-template-columns: 20px minmax(0, 1fr); align-items: center; gap: 7px; border: 1px solid transparent; border-radius: 6px; background: transparent; padding: 6px 8px; color: #475569; cursor: pointer; text-align: left; }
.version-catalog-node:hover, .version-catalog-node.contains-active { border-color: #cbdafa; background: #f7faff; }
.version-catalog-node:focus-visible { position: relative; z-index: 1; outline: 2px solid #002fa7; outline-offset: 2px; }
.version-catalog-node.active { border-color: #002fa7; background: #f7f9ff; box-shadow: 0 0 0 2px rgb(0 47 167 / 13%); color: #174ed9; }
.version-catalog-node.inactive { opacity: .68; }
.level-domain > span:last-child, .level-category-a > span:last-child, .level-category-b > span:last-child { min-width: 0; }
.level-domain strong, .level-domain small, .level-category-a strong, .level-category-a small, .level-category-b strong, .level-category-b small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.level-domain strong, .level-category-a strong, .level-category-b strong { font-size: 12px; font-weight: 760; }
.level-domain small, .level-category-a small, .level-category-b small { margin-top: 2px; color: #718096; font-size: 10px; }
.version-catalog-node .toggle { display: inline-flex; width: 20px; height: 20px; align-items: center; justify-content: center; color: #64748b; }
.level-domain { background: #f7f9fc; }
.level-category-a, .level-category-b { min-height: 39px; }
.level-product { max-width: var(--version-product-card-max-width); min-height: 70px; grid-template-columns: minmax(0, 1fr) 42px; gap: 0; overflow: hidden; border-color: #cfd4dc; border-radius: 4px; background: #fff; padding: 0; }
.level-product > :deep(.product-catalog-card-summary) { grid-column: 1; padding: 8px 7px 8px 9px; }
.version-product-count { display: flex; min-width: 0; height: 100%; grid-column: 2; align-items: center; justify-content: center; gap: 2px; border-left: 1px solid #e3e6eb; background: #fff; color: #002fa7; }
.version-product-count strong, .version-product-count small { display: inline; margin: 0; color: inherit; font-size: 9px; font-weight: 800; line-height: 1; }
.version-catalog-empty { padding: 44px 16px; color: #94a3b8; font-size: 12px; text-align: center; }
.version-catalog-empty-node { width: 100%; max-width: var(--version-product-card-max-width); padding: 8px; color: #94a3b8; font-size: 11px; }
</style>
