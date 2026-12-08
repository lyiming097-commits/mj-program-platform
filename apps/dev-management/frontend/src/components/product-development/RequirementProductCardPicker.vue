<script setup>
import ProductCatalogCardPicker from "./ProductCatalogCardPicker.vue";

defineProps({
  modelValue: { type: [String, Number], default: "" },
  products: { type: Array, default: () => [] },
  selectedProduct: { type: Object, default: null },
  categoryPath: { type: String, default: "" },
  disabled: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
  error: { type: String, default: "" },
  preserveOptionsOnState: { type: Boolean, default: false },
});

const emit = defineEmits(["change", "retry", "update:modelValue"]);
</script>

<template>
  <ProductCatalogCardPicker
    :model-value="modelValue"
    :products="products"
    :selected-product="selectedProduct"
    :context-key="categoryPath"
    :disabled="disabled"
    :loading="loading"
    :error="error"
    :preserve-options-on-state="preserveOptionsOnState"
    label="具体产品（可选）"
    search-aria-label="搜索当前分类下的产品"
    search-placeholder="搜索产品、型号或金蝶编码"
    choice-legend="选择具体产品或当前产品分类共同硬件需求"
    empty-choice-title="当前产品分类"
    :empty-choice-description="categoryPath"
    empty-choice-aria-label="当前产品分类共同硬件需求"
    empty-text="当前产品分类下暂无有效产品。"
    @update:model-value="emit('update:modelValue', $event)"
    @change="emit('change', $event)"
    @retry="emit('retry')"
  />
</template>
