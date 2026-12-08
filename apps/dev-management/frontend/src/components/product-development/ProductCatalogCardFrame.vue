<script setup>
import ProductCatalogCardSummary from "./ProductCatalogCardSummary.vue";

defineProps({
  product: { type: Object, required: true },
  status: { type: String, default: "" },
  selected: { type: Boolean, default: false },
  interactive: { type: Boolean, default: false },
});
</script>

<template>
  <span class="product-catalog-card-frame" :class="{
    'is-historical': product.isHistorical,
    'is-selected': selected,
    'is-interactive': interactive,
  }">
    <slot name="control" />
    <ProductCatalogCardSummary :product="product" />
    <span class="product-catalog-card-frame-status" :title="status">{{ status }}</span>
    <span class="product-catalog-card-frame-action"><slot name="action" /></span>
  </span>
</template>

<style scoped>
.product-catalog-card-frame {
  --product-card-border: #cfd4dc;
  --product-card-divider: #e3e6eb;
  --product-card-accent: #002fa7;
  position: relative;
  display: grid;
  min-width: 0;
  min-height: 72px;
  grid-template-columns: minmax(0, 1fr) 42px;
  grid-template-rows: minmax(0, 1fr) var(--product-card-action-height, 24px);
  overflow: hidden;
  border: 1px solid var(--product-card-border);
  border-radius: 4px;
  background: #fff;
  color: #253044;
  transition: border-color .12s ease, box-shadow .12s ease;
}
.product-catalog-card-frame.is-historical { border-style: dashed; }
.product-catalog-card-frame.is-interactive { cursor: pointer; }
.product-catalog-card-frame:where(.is-interactive):hover { border-color: #8297c5; background: #f7f7f8; }
.product-catalog-card-frame.is-selected { border-color: var(--product-card-accent); box-shadow: 0 0 0 2px rgb(0 47 167 / 16%); }
.product-catalog-card-frame:focus-within { outline: 2px solid var(--product-card-accent); outline-offset: -2px; }
.product-catalog-card-frame > :deep(.product-catalog-card-summary) { grid-column: 1; grid-row: 1 / 3; padding: 8px 7px 8px 9px; }
.product-catalog-card-frame-status { display: flex; min-width: 0; grid-column: 2; grid-row: 1; align-items: center; justify-content: center; overflow: hidden; border-bottom: 1px solid var(--product-card-divider); border-left: 1px solid var(--product-card-divider); background: #f7f7f8; padding: 3px; color: #43536a; font-size: 9px; font-weight: 700; text-align: center; overflow-wrap: anywhere; }
.product-catalog-card-frame-action { display: grid; min-width: 0; grid-column: 2; grid-row: 2; place-items: center; border-left: 1px solid var(--product-card-divider); background: #fff; color: var(--product-card-accent); }
</style>
