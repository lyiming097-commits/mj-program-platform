<script setup>
import ProductArchiveProductDetailSections from "./ProductArchiveProductDetailSections_web.vue";
import { PRODUCT_LIST_DETAIL_DEFAULTS } from "./productListViews.js";

defineOptions({ name: "ProductArchiveDevelopmentListDetail" });
const viewConfig = PRODUCT_LIST_DETAIL_DEFAULTS.developmentVersions;
</script>

<template>
  <ProductArchiveProductDetailSections :view-config="viewConfig" />
</template>
