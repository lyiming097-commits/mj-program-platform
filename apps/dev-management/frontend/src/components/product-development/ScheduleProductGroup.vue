<script setup>
import { FolderTree, Package } from "@lucide/vue";
import ProductCatalogCardSummary from "./ProductCatalogCardSummary.vue";

defineProps({
  group: { type: Object, required: true },
  actionsVisible: { type: Boolean, default: false },
});
</script>

<template>
  <div class="pd-schedule-product-card" :class="{ 'is-historical': group.product?.isHistorical }" role="group" :aria-label="group.name" tabindex="-1">
    <div class="pd-schedule-product-summary" :title="group.path || group.name">
      <ProductCatalogCardSummary v-if="group.product" :product="group.product" :show-status="group.product.isHistorical || group.product.isActive === false" />
      <span v-else class="pd-schedule-scope-summary">
        <span class="pd-schedule-scope-icon" aria-hidden="true"><FolderTree v-if="group.type === 'directory'" :size="20" /><Package v-else :size="20" /></span>
        <span class="pd-schedule-scope-copy"><strong>{{ group.name }}</strong><small v-if="group.path">{{ group.path }}</small></span>
      </span>
    </div>
    <div v-if="actionsVisible" class="pd-schedule-product-actions"><slot name="actions" /></div>
  </div>
</template>

<style scoped>
.pd-schedule-product-card {
  --schedule-product-border: #a9c2ff;
  --schedule-product-title: #002fa7;
  --schedule-product-surface: #f7f9ff;
  --schedule-product-muted: #718096;
  --schedule-product-inset: 9px;
  min-width: 0; border: 1px solid var(--schedule-product-border); border-radius: 8px; background: var(--schedule-product-surface);
}
.pd-schedule-product-card.is-historical { border-style: dashed; }
.pd-schedule-product-summary { min-width: 0; padding: var(--schedule-product-inset); }
.pd-schedule-product-card:focus-visible { outline: 2px solid var(--schedule-product-title); outline-offset: 2px; }
.pd-schedule-product-actions { display: flex; min-width: 0; flex-direction: column; align-items: flex-start; gap: 6px; border-top: 1px solid var(--schedule-product-border); padding: var(--schedule-product-inset); }
.pd-schedule-scope-summary { display: flex; min-width: 0; align-items: center; gap: var(--schedule-product-inset); }
.pd-schedule-scope-icon { display: flex; width: 46px; min-height: 46px; flex-shrink: 0; align-items: center; justify-content: center; border-radius: 4px; background: #f1f5f9; color: var(--schedule-product-muted); }
.pd-schedule-scope-copy { display: grid; min-width: 0; gap: 4px; overflow-wrap: anywhere; }
.pd-schedule-scope-copy strong { color: var(--schedule-product-title); font-size: 13px; line-height: 18px; }
.pd-schedule-scope-copy small { color: var(--schedule-product-muted); font-size: 12px; line-height: 18px; }
</style>
