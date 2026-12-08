<script>
import ProductArchiveProductDetailSections from "./ProductArchiveProductDetailSections_web.vue";

const VIEW_CONFIG = Object.freeze({
  id: "priceReview",
  label: "价格审核",
  sectionAnchors: ["base", "price", "sizePackaging", "otherInfo"],
  hiddenFieldKeys: [],
  visibleFieldKeys: null,
});

export default {
  name: "ProductArchivePriceReviewDetail",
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
