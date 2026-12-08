<script>
import ProductArchiveProductDetailSections from "./ProductArchiveProductDetailSections_web.vue";

const VIEW_CONFIG = Object.freeze({
  id: "prices",
  label: "价格维护",
  // 价格维护展示基础资料、价格信息、尺寸包装和其他费用；具体字段仍由产品权限控制。
  sectionAnchors: ["base", "price", "sizePackaging", "otherInfo"],
  hiddenFieldKeys: [],
  visibleFieldKeys: null,
});

export default {
  name: "ProductArchivePriceListDetail",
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
