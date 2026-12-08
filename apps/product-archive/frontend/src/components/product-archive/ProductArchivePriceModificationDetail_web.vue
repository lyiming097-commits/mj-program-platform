<script>
import ProductArchiveProductDetailSections from "./ProductArchiveProductDetailSections_web.vue";

const VIEW_CONFIG = Object.freeze({
  id: "priceModification",
  label: "价格修改",
  sectionAnchors: ["base", "price", "sizePackaging", "otherInfo"],
  hiddenFieldKeys: [],
  visibleFieldKeys: null,
});

export default {
  name: "ProductArchivePriceModificationDetail",
  components: {
    ProductArchiveProductDetailSections,
  },
  setup() {
    return {
      viewConfig: VIEW_CONFIG,
    };
  },
};
</script>

<template>
  <ProductArchiveProductDetailSections :view-config="viewConfig" />
</template>
