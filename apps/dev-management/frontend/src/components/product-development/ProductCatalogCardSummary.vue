<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { Package } from "@lucide/vue";

import { selectProductCatalogCardFit } from "./product-catalog-card-fit";

const props = defineProps({
  product: { type: Object, required: true },
  showStatus: { type: Boolean, default: false },
});
const emit = defineEmits(["content-size-change"]);

const coverFailed = ref(false);
const summaryElement = ref(null);
const titleElement = ref(null);
const identityElement = ref(null);
const fullNameElement = ref(null);
const fit = ref("normal");
let resizeObserver = null;
let measureFrame = null;
let sizeFrame = null;
let lastReportedHeight = null;
let measurementContext = null;
const productIdentity = computed(() => [
  Number(props.product?.productArchiveId) || "",
  Number(props.product?.customProductId) || "",
  props.product?.coverThumbnailUrl || "",
  props.product?.hasCoverImage === true,
].join(":"));
const coverUrl = computed(() => {
  const customUrl = String(props.product?.coverThumbnailUrl || "").trim();
  if (customUrl) return customUrl;
  const id = Number(props.product?.productArchiveId);
  return Number.isInteger(id) && id > 0
    ? `/api/product-archive/products/${id}/image/?slot=cover&variant=thumbnail`
    : "";
});
const showCover = computed(() => (
  props.product?.hasCoverImage === true
  && !coverFailed.value
  && Boolean(coverUrl.value)
));
const title = computed(() => props.product?.abbr || props.product?.name || "未命名产品");
const identity = computed(() => (
  props.product?.model
  || props.product?.kingdeeCode
  || (props.product?.isHistorical ? "历史产品快照" : "未提供产品型号")
));
const fullName = computed(() => {
  const name = props.product?.name || "未命名产品";
  if (!props.product?.isHistorical) return name;
  return name === title.value ? "历史产品快照" : `${name} · 历史产品快照`;
});
const status = computed(() => {
  if (!props.showStatus) return "";
  if (props.product?.isHistorical) return "历史";
  return props.product?.lifecycle || (props.product?.isActive === false ? "已失效" : "有效");
});

watch(productIdentity, () => {
  coverFailed.value = false;
});

function textWidth(element, normalFontSize) {
  if (!element || typeof window === "undefined") return 0;
  measurementContext ||= document.createElement("canvas").getContext("2d");
  const context = measurementContext;
  if (!context) return element.scrollWidth;
  const style = window.getComputedStyle(element);
  context.font = [
    style.fontStyle,
    style.fontVariant,
    style.fontWeight,
    `${normalFontSize}px`,
    style.fontFamily,
  ].filter(Boolean).join(" ");
  return context.measureText(element.textContent || "").width;
}

function reportContentHeight() {
  if (sizeFrame !== null) window.cancelAnimationFrame(sizeFrame);
  sizeFrame = window.requestAnimationFrame(() => {
    sizeFrame = null;
    const element = summaryElement.value;
    if (!element) return;
    const height = Math.ceil(element.scrollHeight);
    if (!height || height === lastReportedHeight) return;
    lastReportedHeight = height;
    emit("content-size-change", height);
  });
}

function measureFit() {
  measureFrame = null;
  const titleNode = titleElement.value;
  const identityNode = identityElement.value;
  const fullNameNode = fullNameElement.value;
  if (!summaryElement.value || !titleNode || !identityNode || !fullNameNode) return;

  const nextFit = selectProductCatalogCardFit({
    availableWidths: {
      title: titleNode.clientWidth,
      identity: identityNode.clientWidth,
      fullName: fullNameNode.clientWidth,
    },
    textWidths: {
      title: textWidth(titleNode, 13),
      identity: textWidth(identityNode, 10),
      fullName: textWidth(fullNameNode, 9),
    },
  });
  if (fit.value !== nextFit) fit.value = nextFit;
  void nextTick(reportContentHeight);
}

function scheduleMeasurement() {
  if (typeof window === "undefined" || measureFrame !== null) return;
  measureFrame = window.requestAnimationFrame(measureFit);
}

watch(
  () => [title.value, identity.value, fullName.value, status.value],
  () => {
    fit.value = "normal";
    lastReportedHeight = null;
    void nextTick(scheduleMeasurement);
  },
);

onMounted(() => {
  if (typeof ResizeObserver !== "undefined") {
    resizeObserver = new ResizeObserver(scheduleMeasurement);
    resizeObserver.observe(summaryElement.value);
  }
  scheduleMeasurement();
  if (document.fonts?.ready) {
    document.fonts.ready.then(scheduleMeasurement).catch(() => {});
  }
});

onBeforeUnmount(() => {
  resizeObserver?.disconnect();
  if (measureFrame !== null) window.cancelAnimationFrame(measureFrame);
  if (sizeFrame !== null) window.cancelAnimationFrame(sizeFrame);
});
</script>

<template>
  <span ref="summaryElement" class="product-catalog-card-summary" :data-fit="fit">
    <span class="product-catalog-card-cover" aria-hidden="true">
      <img v-if="showCover" :src="coverUrl" alt="" @error="coverFailed = true" />
      <Package v-else :size="20" />
    </span>
    <span class="product-catalog-card-copy">
      <span class="product-catalog-card-title-row">
        <strong ref="titleElement">{{ title }}</strong>
        <em
          v-if="status"
          class="product-catalog-card-status"
          :class="{
            'is-inactive': product.isActive === false,
            'is-historical': product.isHistorical,
          }"
          :title="status"
        >{{ status }}</em>
      </span>
      <span ref="identityElement" class="product-catalog-card-identity">{{ identity }}</span>
      <small ref="fullNameElement" class="product-catalog-card-full-name">{{ fullName }}</small>
    </span>
  </span>
</template>

<style scoped>
.product-catalog-card-summary {
  display: flex;
  width: 100%;
  min-width: 0;
  align-items: center;
  gap: 9px;
  letter-spacing: 0;
}
.product-catalog-card-cover {
  display: grid;
  width: 46px;
  height: 46px;
  flex: 0 0 46px;
  place-items: center;
  overflow: hidden;
  border: 1px solid #dce1e7;
  border-radius: 3px;
  background: #f2f3f5;
  color: #8b96a6;
}
.product-catalog-card-cover img { width: 100%; height: 100%; object-fit: contain; }
.product-catalog-card-copy { display: block; min-width: 0; flex: 1 1 auto; }
.product-catalog-card-title-row { display: flex; min-width: 0; align-items: center; gap: 5px; }
.product-catalog-card-title-row strong,
.product-catalog-card-identity,
.product-catalog-card-full-name {
  display: block;
  max-width: 100%;
  white-space: nowrap;
}
.product-catalog-card-title-row strong { min-width: 0; flex: 1 1 auto; color: #002fa7; font-size: 13px; font-weight: 800; line-height: 17px; }
.product-catalog-card-status { max-width: 58px; flex: 0 1 auto; overflow: hidden; border-radius: 3px; background: #eef0f3; padding: 1px 4px; color: #526176; font-size: 8px; font-style: normal; font-weight: 750; line-height: 13px; text-overflow: ellipsis; white-space: nowrap; }
.product-catalog-card-status.is-inactive { background: #fff0f1; color: #9b3b45; }
.product-catalog-card-status.is-historical { background: #f0f1f3; color: #687386; }
.product-catalog-card-identity { margin-top: 2px; color: #3e4b5e; font-size: 10px; font-weight: 650; line-height: 14px; }
.product-catalog-card-full-name { margin-top: 2px; color: #7a8594; font-size: 9px; line-height: 13px; }
.product-catalog-card-summary[data-fit="compact"] .product-catalog-card-title-row strong { font-size: 12px; line-height: 16px; }
.product-catalog-card-summary[data-fit="compact"] .product-catalog-card-identity { font-size: 9px; line-height: 13px; }
.product-catalog-card-summary[data-fit="compact"] .product-catalog-card-full-name { font-size: 8.5px; line-height: 12px; }
.product-catalog-card-summary[data-fit="dense"] .product-catalog-card-title-row strong,
.product-catalog-card-summary[data-fit="wrapped"] .product-catalog-card-title-row strong { font-size: 10px; line-height: 14px; }
.product-catalog-card-summary[data-fit="dense"] .product-catalog-card-identity,
.product-catalog-card-summary[data-fit="dense"] .product-catalog-card-full-name,
.product-catalog-card-summary[data-fit="wrapped"] .product-catalog-card-identity,
.product-catalog-card-summary[data-fit="wrapped"] .product-catalog-card-full-name { font-size: 8px; line-height: 11px; }
.product-catalog-card-summary[data-fit="wrapped"] { align-items: flex-start; }
.product-catalog-card-summary[data-fit="wrapped"] .product-catalog-card-title-row { align-items: flex-start; }
.product-catalog-card-summary[data-fit="wrapped"] .product-catalog-card-title-row strong,
.product-catalog-card-summary[data-fit="wrapped"] .product-catalog-card-identity,
.product-catalog-card-summary[data-fit="wrapped"] .product-catalog-card-full-name {
  white-space: normal;
  overflow-wrap: anywhere;
  word-break: break-word;
}
</style>
