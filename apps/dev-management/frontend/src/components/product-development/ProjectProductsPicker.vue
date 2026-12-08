<script setup>
import { computed, nextTick, ref, useId, watch } from "vue";
import { ChevronUp, Plus, X } from "@lucide/vue";
import { useSharedProductCatalog } from "@/data/useSharedProductCatalog";
import ConcreteProductSourcePicker from "./ConcreteProductSourcePicker.vue";
import ProductCatalogCardFrame from "./ProductCatalogCardFrame.vue";
import { projectProductCard, projectProductCardStatus, projectProductKey, projectProductPath, projectProducts } from "./project-products.js";

const props = defineProps({
  products: { type: Array, default: () => [] },
  disabled: { type: Boolean, default: false },
  readonly: { type: Boolean, default: false },
  label: { type: String, default: "项目产品（可选）" },
});
const emit = defineEmits(["change"]);
const adding = ref(false);
const selection = ref(null);
const addButton = ref(null);
const pickerId = `project-products-${useId()}`;

const productCatalog = useSharedProductCatalog();
const productCards = computed(() => props.products.map((product) => ({
  product,
  card: projectProductCard(product, productCatalog.items.value, productCatalog.loaded.value),
})));
watch(() => props.products.some((product) => product.productSource !== "custom" && Number(product.productArchiveId) > 0), hasArchive => {
  if (hasArchive) void productCatalog.load().catch(() => {});
}, { immediate: true });

const canAddSelection = computed(() => Boolean(
  selection.value?.productSource === "custom" ? selection.value.customProductId : selection.value?.productArchiveId,
) && !props.products.some((product) => projectProductKey(product) === projectProductKey(selection.value)));

function addProduct(product) {
  selection.value = product;
  if (props.disabled || props.readonly || !(product?.productSource === "custom" ? product.customProductId : product?.productArchiveId)) return;
  if (product.productIsActive === false) return;
  const products = projectProducts({ products: props.products });
  if (!products.some((item) => projectProductKey(item) === projectProductKey(product))) emit("change", [...products, product]);
}
defineExpose({ focus: () => addButton.value?.focus() });

function closePicker() {
  if (props.disabled) return;
  adding.value = false;
  selection.value = null;
  nextTick(() => addButton.value?.focus());
}

function togglePicker() {
  if (props.disabled || props.readonly) return;
  if (adding.value) closePicker();
  else adding.value = true;
}



</script>

<template>
  <div class="pd-form-field pd-form-field--wide project-products-picker" data-project-products-picker>
    <div  class="project-products-head">
      <div class="project-products-heading">
        <span>{{ label }}</span>
        <span class="project-products-count">已关联 {{ products.length }} 个</span>
      </div>
      <button v-if="!readonly" ref="addButton" type="button" class="project-products-button" :class="{ 'project-products-button--secondary': adding }" :disabled="disabled" :aria-expanded="adding" :aria-controls="pickerId" data-ai-action="project.products.add" @click="togglePicker">
        <ChevronUp v-if="adding" :size="16" aria-hidden="true" /><Plus v-else :size="16" aria-hidden="true" />{{ adding ? "收起产品选择" : "添加产品" }}
      </button>
    </div>
    <ul v-if="products.length" class="project-products-list" aria-label="已关联产品">

        <li v-for="{ product, card } in productCards" :key="projectProductKey(product)" class="project-product-card">
          <ProductCatalogCardFrame :product="card" :status="projectProductCardStatus(card)" class="project-product-frame">
            <template #action>
              <button v-if="!readonly" type="button" class="project-product-remove" :disabled="disabled" :title="`移除产品 ${product.customProduct?.name || product.product || '历史产品'}`" :aria-label="`移除产品 ${product.customProduct?.name || product.product || '历史产品'}`" data-ai-action="project.products.remove" @click="emit('change', products.filter((item) => projectProductKey(item) !== projectProductKey(product)))"><X :size="16" aria-hidden="true" /></button>
            </template>
          </ProductCatalogCardFrame>
          <div class="project-product-metadata">
            <small>{{ product.productSource === "custom" ? "自定义产品树" : "产品档案" }} · {{ projectProductPath(product) || "历史路径未记录" }}</small>
            <small v-if="product.productKingdeeCode || card.kingdeeCode">编码：{{ product.productKingdeeCode || card.kingdeeCode }}</small>
            <small v-if="card.isActive === false">已停用，保留历史关联</small>
          </div>
        </li>

    </ul>
    <span v-else class="project-products-empty">未关联产品</span>

    <div v-if="adding && !readonly" :id="pickerId" :class="{ 'project-products-selection': true }">
      <ConcreteProductSourcePicker :value="selection" :disabled="disabled" :allow-empty="false" hierarchical label="选择要添加的产品" @change="addProduct" />
      <button v-if="canAddSelection" type="button" :class="'project-products-button project-products-retry'" :disabled="disabled" data-ai-action="project.products.add-selected" @click="addProduct(selection)"><Plus  :size="16" aria-hidden="true" />添加所选产品</button>
    </div>
  </div>
</template>

<style scoped>
.project-products-picker {
  --product-list-gap: 8px;
  gap: var(--product-list-gap);
  min-width: 0;
}
.project-products-list { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--product-list-gap); }
.project-products-list small { color: var(--mj-text-muted, #64748b); font-size: 12px; }
.project-products-picker > button { display: inline-flex; align-items: center; gap: 4px; justify-self: start; }
.project-product-card { display: grid; min-width: 0; gap: 6px; }
.project-product-frame { --product-card-action-height: 32px; }
.project-product-remove { display: flex; width: 100%; height: 100%; align-items: center; justify-content: center; border: 0; border-radius: 0; background: #fff; padding: 0; color: var(--product-card-accent); cursor: pointer; }
.project-product-remove:hover:not(:disabled) { background: var(--mj-danger-soft, #fef2f2); color: var(--mj-danger, #dc2626); }
.project-product-remove:disabled { opacity: .55; cursor: not-allowed; }
.project-product-remove:focus-visible { outline: 2px solid var(--product-card-accent); outline-offset: -2px; }
.project-product-metadata { display: grid; min-width: 0; gap: 2px; padding-inline: 2px; line-height: 18px; overflow-wrap: anywhere; }
.project-products-picker {
    --project-products-primary: var(--mj-primary, #2563eb);
    --project-products-primary-hover: var(--mj-primary-hover, #1d4ed8);
    --project-products-border: var(--mj-border, #e2e8f0);
    --project-products-surface: var(--mj-surface-muted, #f8fafc);
    --project-products-control-height: 36px;
    --project-products-control-radius: 6px;
    --project-products-panel-inset: 12px;
    display: grid;
    width: 100%;
    grid-column: 1 / -1;
    container: project-products / inline-size;
  }
.project-products-head { display: flex; min-width: 0; align-items: center; justify-content: space-between; gap: 8px; }
.project-products-heading { display: flex; min-width: 0; flex-wrap: wrap; align-items: center; gap: 6px; color: var(--mj-text-body, #475569); font-size: 12px; font-weight: 750; overflow-wrap: anywhere; }
.project-products-count { border-radius: 4px; background: var(--project-products-surface); padding: 2px 6px; color: var(--mj-text-muted, #64748b); font-size: 11px; font-weight: 600; white-space: nowrap; }
.project-products-list { align-items: start; gap: 12px 8px; }
.project-products-button { display: inline-flex; min-height: var(--project-products-control-height); flex-shrink: 0; align-items: center; justify-content: center; gap: 6px; border: 1px solid var(--project-products-primary); border-radius: var(--project-products-control-radius); background: var(--project-products-primary); padding: 0 10px; color: #fff; font-size: 12px; font-weight: 700; line-height: 18px; white-space: nowrap; cursor: pointer; }
.project-products-button:hover:not(:disabled) { border-color: var(--project-products-primary-hover); background: var(--project-products-primary-hover); }
.project-products-button--secondary { border-color: var(--project-products-border); background: #fff; color: var(--mj-text-body, #475569); }
.project-products-button--secondary:hover:not(:disabled) { border-color: var(--project-products-primary); background: var(--mj-primary-soft, #eff6ff); color: var(--project-products-primary-hover); }
.project-products-button:focus-visible { outline: 2px solid var(--project-products-primary); outline-offset: 2px; }
.project-products-button:disabled { opacity: .55; cursor: not-allowed; }
.project-products-empty { border: 1px dashed var(--project-products-border); border-radius: var(--project-products-control-radius); background: var(--project-products-surface); padding: var(--project-products-panel-inset); color: var(--mj-text-muted, #64748b); font-size: 12px; }
.project-products-selection { display: grid; min-width: 0; gap: 12px; border-top: 1px solid var(--project-products-border); border-radius: var(--project-products-control-radius); background: var(--project-products-surface); padding: var(--project-products-panel-inset); }
.project-products-selection :deep(.product-card-picker-head > span) { min-width: 0; overflow-wrap: anywhere; }
.project-products-retry { justify-self: start; }
@container project-products (min-width: 480px) {
  .project-products-list { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@container project-products (max-width: 479px) {
  .project-products-selection :deep(.product-card-picker-head) { align-items: stretch; flex-direction: column; }
  .project-products-selection :deep(.product-card-picker-search) { width: 100%; }
  .project-products-selection :deep(.product-card-picker-grid) { grid-template-columns: 1fr; }
}
</style>
