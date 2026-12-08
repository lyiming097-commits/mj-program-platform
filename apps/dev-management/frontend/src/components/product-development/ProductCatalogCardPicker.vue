<script setup>
import { computed, ref, useId, watch } from "vue";
import { Check, Search } from "@lucide/vue";

import { mergeProductCardOptions } from "@/data/product-catalog-selection";

import ProductCatalogCardFrame from "./ProductCatalogCardFrame.vue";

const props = defineProps({
  modelValue: { type: [String, Number], default: "" },
  products: { type: Array, default: () => [] },
  idField: { type: String, default: "productArchiveId" },
  identityLabel: { type: String, default: "金蝶编码" },
  selectedProduct: { type: Object, default: null },
  contextKey: { type: String, default: "" },
  label: { type: String, default: "具体产品（可选）" },
  searchAriaLabel: { type: String, default: "搜索产品" },
  searchPlaceholder: { type: String, default: "搜索产品、型号或金蝶编码" },
  choiceLegend: { type: String, default: "选择具体产品" },
  emptyChoiceTitle: { type: String, default: "" },
  emptyChoiceDescription: { type: String, default: "" },
  emptyChoiceAriaLabel: { type: String, default: "不关联产品" },
  emptyText: { type: String, default: "暂无可选产品。" },
  disabled: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
  error: { type: String, default: "" },
  showSearch: { type: Boolean, default: true },
  preserveOptionsOnState: { type: Boolean, default: false },
});

const emit = defineEmits(["change", "retry", "update:modelValue"]);
const searchQuery = ref("");
const pickerId = useId();
const radioName = `${pickerId}-product`;
const pickerLabelId = `${pickerId}-label`;

const selectedValue = computed(() => String(props.modelValue || ""));
const normalizedQuery = computed(() => searchQuery.value.trim().toLocaleLowerCase("zh-CN"));
const availableProducts = computed(() => mergeProductCardOptions(
  props.products,
  props.selectedProduct,
  props.idField,
));
const filteredProducts = computed(() => {
  if (!normalizedQuery.value) return availableProducts.value;
  return availableProducts.value.filter((product) => [
    product.productDomain,
    product.categoryA,
    product.categoryB,
    product.name,
    product.abbr,
    product.model,
    product.kingdeeCode,
    product.brand,
    product.lifecycle,
  ].some((value) => String(value || "").toLocaleLowerCase("zh-CN").includes(normalizedQuery.value)));
});
const showProductCards = computed(() => (
  filteredProducts.value.length > 0
  && ((!props.loading && !props.error) || props.preserveOptionsOnState)
));

function productStatus(product) {
  return product.lifecycle || (product.isHistorical ? "历史" : product.isActive === false ? "已失效" : "有效");
}

function productAccessibleLabel(product) {
  return [
    product.abbr || product.name || "未命名产品",
    product.model ? `型号 ${product.model}` : "",
    product.kingdeeCode ? `${props.identityLabel} ${product.kingdeeCode}` : "",
    product.name && product.name !== product.abbr ? `全称 ${product.name}` : "",
    productStatus(product),
    product.disabled ? "不可重新选择" : "",
  ].filter(Boolean).join("，");
}

function selectValue(value) {
  emit("update:modelValue", value);
  emit("change", value);
}

watch(() => props.contextKey, () => {
  searchQuery.value = "";
});
</script>

<template>
  <section class="product-card-picker" :aria-labelledby="pickerLabelId">
    <div class="product-card-picker-head">
      <span :id="pickerLabelId">{{ label }}</span>
      <label v-if="showSearch" class="product-card-picker-search">
        <Search :size="14" aria-hidden="true" />
        <input
          v-model="searchQuery"
          type="search"
          :aria-label="searchAriaLabel"
          :placeholder="searchPlaceholder"
          :disabled="disabled || loading || Boolean(error)"
        />
      </label>
    </div>

    <div v-if="error" class="product-card-picker-state is-error" role="alert">
      <span>产品加载失败：{{ error }}</span>
      <button type="button" :disabled="disabled" @click="emit('retry')">重试</button>
    </div>

    <fieldset class="product-card-picker-options" :disabled="disabled || loading || Boolean(error)">
      <legend class="product-card-picker-legend">{{ choiceLegend }}</legend>
      <label v-if="emptyChoiceTitle" class="product-card-picker-empty-choice" :class="{ 'is-selected': !selectedValue }">
        <input
          class="product-card-picker-input"
          type="radio"
          :name="radioName"
          value=""
          :checked="!selectedValue"
          :aria-label="emptyChoiceAriaLabel"
          @change="selectValue('')"
        />
        <span>
          <strong>{{ emptyChoiceTitle }}</strong>
          <small>{{ emptyChoiceDescription }}</small>
        </span>
        <span class="product-card-picker-mark" aria-hidden="true">
          <Check v-if="!selectedValue" :size="15" />
        </span>
      </label>

      <div v-if="loading" class="product-card-picker-state" role="status">正在加载产品...</div>
      <div v-if="!loading && !error && !filteredProducts.length" class="product-card-picker-state">
        {{ normalizedQuery ? "没有匹配的产品。" : emptyText }}
      </div>
      <div v-if="showProductCards" class="product-card-picker-grid">
        <label
          v-for="product in filteredProducts"
          :key="product[idField]"
          class="product-card-picker-card"
          :class="{
            'is-selected': selectedValue === String(product[idField]),
            'is-historical': product.isHistorical,
            'is-disabled': product.disabled,
          }"
        >
          <ProductCatalogCardFrame :product="product" :status="productStatus(product)" :selected="selectedValue === String(product[idField])" interactive>
            <template #control>
              <input
                class="product-card-picker-input"
                type="radio"
                :name="radioName"
                :value="String(product[idField])"
                :checked="selectedValue === String(product[idField])"
                :aria-label="productAccessibleLabel(product)"
                :disabled="product.disabled"
                @change="selectValue(String(product[idField]))"
              />
            </template>
            <template #action>
              <span class="product-card-picker-mark" aria-hidden="true">
                <Check v-if="selectedValue === String(product[idField])" :size="15" />
              </span>
            </template>
          </ProductCatalogCardFrame>
        </label>
      </div>
    </fieldset>
  </section>
</template>

<style scoped>
.product-card-picker { display: grid; min-width: 0; grid-column: 1 / -1; gap: 8px; }
.product-card-picker-head { display: flex; min-width: 0; align-items: center; justify-content: space-between; gap: 10px; }
.product-card-picker-head > span { color: #475569; font-size: 11px; font-weight: 750; line-height: 16px; }
.product-card-picker-search { display: flex; width: min(286px, 58%); height: 34px; align-items: center; gap: 7px; border: 1px solid #cfd4dc; border-radius: 4px; background: #fff; padding: 0 9px; color: #718096; }
.product-card-picker-search:focus-within { border-color: #002fa7; box-shadow: 0 0 0 2px rgb(0 47 167 / 14%); }
.product-card-picker-search input { min-width: 0; width: 100%; height: 32px; border: 0; outline: 0; background: transparent; padding: 0; color: #253044; font: inherit; font-size: 11px; }
.product-card-picker-search input::placeholder { color: #8b96a6; }
.product-card-picker-search:has(input:disabled) { background: #f7f7f8; opacity: .68; }
.product-card-picker-options { display: grid; min-width: 0; gap: 8px; margin: 0; border: 0; padding: 0; }
.product-card-picker-legend { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); clip-path: inset(50%); white-space: nowrap; }
.product-card-picker-input { position: absolute; width: 1px; height: 1px; overflow: hidden; opacity: 0; pointer-events: none; }
.product-card-picker-empty-choice { display: grid; min-width: 0; min-height: 54px; grid-template-columns: minmax(0, 1fr) 42px; align-items: center; overflow: hidden; border: 1px solid #cfd4dc; border-radius: 4px; background: #fff; color: #253044; cursor: pointer; }
.product-card-picker-empty-choice > span:first-of-type { display: block; min-width: 0; padding: 8px 11px; }
.product-card-picker-empty-choice strong, .product-card-picker-empty-choice small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.product-card-picker-empty-choice strong { color: #002fa7; font-size: 12px; font-weight: 800; line-height: 17px; }
.product-card-picker-empty-choice small { margin-top: 2px; color: #697587; font-size: 10px; line-height: 14px; }
.product-card-picker-grid { display: grid; max-height: min(300px, 38dvh); grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 7px; overflow-y: auto; padding: 2px; scrollbar-gutter: stable; }
.product-card-picker-card { position: relative; display: grid; min-width: 0; border-radius: 4px; cursor: pointer; }
.product-card-picker-card.is-disabled { cursor: not-allowed; opacity: .68; }
.product-card-picker-card.is-disabled :deep(.product-catalog-card-frame),
.product-card-picker-options:disabled :deep(.product-catalog-card-frame) { cursor: not-allowed; }
.product-card-picker-mark { display: grid; width: 100%; height: 100%; place-items: center; background: #fff; color: #002fa7; }
.product-card-picker-empty-choice > .product-card-picker-mark { border-left: 1px solid #e3e6eb; }
.product-card-picker-mark::before { width: 8px; height: 8px; border: 1px solid #aab2be; border-radius: 50%; content: ""; }
.is-selected .product-card-picker-mark::before { display: none; }
.product-card-picker-empty-choice:hover { border-color: #8297c5; background: #f7f7f8; }
.product-card-picker-empty-choice.is-selected { border-color: #002fa7; box-shadow: 0 0 0 2px rgb(0 47 167 / 16%); }
.product-card-picker-card:focus-within { outline: 2px solid #002fa7; outline-offset: -2px; }
.product-card-picker-empty-choice:focus-within { outline: 2px solid #002fa7; outline-offset: 2px; }
.product-card-picker-options:disabled .product-card-picker-card, .product-card-picker-options:disabled .product-card-picker-empty-choice { cursor: not-allowed; opacity: .68; }
.product-card-picker-state { display: flex; min-height: 58px; align-items: center; justify-content: center; gap: 9px; border: 1px dashed #cfd4dc; border-radius: 4px; background: #f7f7f8; padding: 12px; color: #697587; font-size: 11px; text-align: center; }
.product-card-picker-state.is-error { border-style: solid; border-color: #e9b8be; background: #fff; color: #8f2632; }
.product-card-picker-state button { min-height: 30px; border: 1px solid #b84956; border-radius: 4px; background: #fff; padding: 0 10px; color: #8f2632; cursor: pointer; }
</style>
