<script>
import { computed, Fragment, h, nextTick, watch } from "vue";
import { FileBadge, Layers, Package, Plus } from "@lucide/vue";
import ProductArchiveProductGallery from "./ProductArchiveProductGallery_web.vue";
import ProductArchiveSizeImage from "./ProductArchiveSizeImage_web.vue";
import ProductArchiveCommodityFields from "./ProductArchiveCommodityFields_web.vue";
import ProductArchiveOtherInfoFields from "./ProductArchiveOtherInfoFields_web.vue";
import ProductArchiveOptionalGroups from "./ProductArchiveOptionalGroups_web.vue";
import ProductArchiveOptionalSummary from "./ProductArchiveOptionalSummary_web.vue";
import ProductArchiveDevelopmentVersions from "./ProductArchiveDevelopmentVersions_web.vue";
import ProductArchiveMaterialFiles from "./ProductArchiveMaterialFiles_web.vue";
import ProductArchiveIntroductionVideo from "./ProductArchiveIntroductionVideo_web.vue";
import ProductArchiveManualQr from "./ProductArchiveManualQr_web.vue";
import { productDomainCommoditySummaryOnly, productDomainDetailFieldAllowed } from "./productDomainViewFields.js";
import {
  PRODUCT_MATERIAL_MISSING_TEXT,
  productMaterialDisplayValue,
} from "./productMaterialDisplay.js";
import { useProductArchiveWorkspaceContext } from "./ProductArchiveWorkspaceContext_web";

const CATEGORY_LABELS = {
  productDomain: "产品域",
  levelTwo: "一级分类",
  category: "二级分类",
  levelFour: "三级分类",
};

const BASIC_TEXT_LABELS = {
  shortName: "产品简称",
  name: "产品名称",
  model: "规格型号",
  kingdeeCode: "金蝶代码",
  unit: "单位",
  brand: "品牌",
  status: "产品状态",
};

const PRODUCT_STATUS_FIELD_LABELS = {
  productAttribute: "产品属性",
  lifecycle: "生命周期",
};

const PRODUCT_ATTRIBUTE_BADGE_CLASSES = {
  普通产品: "border-slate-200 bg-slate-50 text-slate-600",
  推荐产品: "border-blue-100 bg-blue-50 text-blue-700",
  流量产品: "border-violet-100 bg-violet-50 text-violet-700",
  明星产品: "border-amber-100 bg-amber-50 text-amber-700",
};

const SIZE_FIELD_KEYS = ["sizeImage", "packageInfo", "grossWeight", "netWeight", "packageSize", "productSize"];
const PRICE_LABELS = {
  "priceInfo.a0Factor": "A0系数", "priceInfo.a1Factor": "A1系数", "priceInfo.salespersonFactor": "业务员系数",
  "priceInfo.dealerFactor": "经销商系数", "priceInfo.budgetFactor": "预算系数", "priceInfo.marketFactor": "市场参考系数",
  "priceInfo.a0Auto": "A0参考价", "priceInfo.a1Auto": "A1参考价", "priceInfo.salespersonAuto": "业务员参考价",
  "priceInfo.dealerAuto": "经销商参考价", "priceInfo.budgetAuto": "预算参考价", "priceInfo.marketAuto": "市场参考价",
  "priceInfo.bomPrice": "BOM价格", "priceInfo.a1Approved": "A1手工价",
};
const PRICE_GROUP_LABELS = { factorLabel: "价格系数", autoLabel: "参考价格", approvedLabel: "手工价格" };

function fieldGroup(key, className, items) {
  return { key, className, items };
}

const DetailFieldLayout = {
  props: { layout: { type: Array, required: true } },
  setup(props, { slots }) {
    function renderItem(item) {
      if (typeof item === "string") {
        return h(Fragment, { key: item }, slots.default({ fieldKey: item }));
      }
      return h("div", { key: item.key, class: item.className }, item.items.map(renderItem));
    }
    return () => props.layout.map(renderItem);
  },
};

function resizeProductDetailTextarea(element) {
  if (!element) return;
  const styles = window.getComputedStyle(element);
  const lineHeight = Number.parseFloat(styles.lineHeight) || 18;
  const paddingY = Number.parseFloat(styles.paddingTop) + Number.parseFloat(styles.paddingBottom);
  const borderY = Number.parseFloat(styles.borderTopWidth) + Number.parseFloat(styles.borderBottomWidth);
  const maxHeight = lineHeight * 4 + paddingY + borderY;
  element.style.height = "auto";
  element.style.maxHeight = `${maxHeight}px`;
  const nextHeight = Math.min(element.scrollHeight, maxHeight);
  element.style.height = `${nextHeight}px`;
  element.style.overflowY = element.scrollHeight > maxHeight + 1 ? "auto" : "hidden";
}

const productAutoTextarea = {
  mounted(element) {
    nextTick(() => resizeProductDetailTextarea(element));
  },
  updated(element) {
    nextTick(() => resizeProductDetailTextarea(element));
  },
};

export default {
  name: "ProductArchiveProductDetailSections",
  components: {
    DetailFieldLayout,
    FileBadge,
    Layers,
    Plus,
    ProductArchiveProductGallery,
    ProductArchiveSizeImage,
    ProductArchiveCommodityFields,
    ProductArchiveOtherInfoFields,
    ProductArchiveOptionalGroups,
    ProductArchiveOptionalSummary,
    ProductArchiveIntroductionVideo,
    ProductArchiveMaterialFiles,
    ProductArchiveManualQr,
    ProductArchiveDevelopmentVersions,
  },
  directives: {
    productAutoTextarea,
  },
  props: {
    viewConfig: {
      type: Object,
      default: () => ({}),
    },
  },
  emits: ["section-anchors-change"],
  setup(props, { emit }) {
    const context = useProductArchiveWorkspaceContext();
    const config = computed(() => props.viewConfig || {});
    const hiddenFieldKeys = computed(() => new Set(
      Array.isArray(config.value.hiddenFieldKeys) ? config.value.hiddenFieldKeys : [],
    ));
    const visibleFieldKeys = computed(() => (
      Array.isArray(config.value.visibleFieldKeys)
        ? new Set(config.value.visibleFieldKeys)
        : null
    ));
    const allowedSectionAnchors = computed(() => (
      Array.isArray(config.value.sectionAnchors)
        ? new Set(config.value.sectionAnchors)
        : null
    ));

    function detailSectionAllowed(anchor) {
      const allowed = allowedSectionAnchors.value;
      return !allowed || allowed.has(anchor) || (anchor === "commodity" && allowed.has("base"));
    }

    const fieldRanks = computed(() => (
      Array.isArray(config.value.fieldOrder)
        ? new Map(config.value.fieldOrder.map((key, index) => [key, index]))
        : null
    ));
    const productDomain = computed(() => (
      String(context.selectedProduct.value?.productDomain || config.value.domainName || "").trim()
    ));
    const domainSlug = computed(() => config.value.domainSlug || "");

    function detailFieldVisible(key) {
      if (key === "productDomain" && context.desktopDomainDetail.value) return false;
      const group = Object.hasOwn(CATEGORY_LABELS, key) ? "categoryInfo"
        : key.startsWith("parameter.") ? "parameterInfo" : key;
      const allowed = visibleFieldKeys.value;
      const hidden = hiddenFieldKeys.value;
      return !hidden.has(key) && !hidden.has(group)
        && (!allowed || allowed.has(key) || allowed.has(group))
        && productDomainDetailFieldAllowed(domainSlug.value, key)
        && context.productFieldVisible(key, productDomain.value);
    }

    function orderedFields(items, keyOf = key => key) {
      const ranks = fieldRanks.value;
      if (!ranks) return items;
      return [...items].sort((left, right) => (
        (ranks.get(keyOf(left)) ?? ranks.size) - (ranks.get(keyOf(right)) ?? ranks.size)
      ));
    }

    const detailCustomProductFields = computed(() => {
      const fields = context.visibleCustomProductFields.value || [];
      return orderedFields(fields.filter(field => detailFieldVisible(field.key)), field => field.key);
    });

    const detailBaseLayout = computed(() => {
      const categories = Object.keys(CATEGORY_LABELS).filter(detailFieldVisible);
      const textKeys = [
        ...context.PRODUCT_BASE_DETAIL_FIELD_KEYS,
        ...(domainSlug.value === "software" || fieldRanks.value?.has("status") ? ["status"] : []),
      ].filter(detailFieldVisible);
      const gallery = detailFieldVisible("imageData");
      if (context.desktopDomainDetail.value) {
        const fields = orderedFields([
          ...textKeys,
          ...(!fieldRanks.value ? detailCustomProductFields.value.map(field => field.key) : []),
        ]);
        const statuses = fields.filter(key => Object.hasOwn(PRODUCT_STATUS_FIELD_LABELS, key));
        const layout = fields.flatMap(key => {
          if (key === statuses[0]) return [fieldGroup("status", "col-span-2 grid grid-cols-2 gap-3", statuses)];
          return statuses.includes(key) ? [] : [key];
        });
        const details = [
          ...(categories.length ? [fieldGroup("classification", "col-span-2 grid auto-cols-fr grid-flow-col gap-3", categories)] : []),
          ...layout,
        ];
        return [
          fieldGroup("basics", ["product-base-readonly-layout", "is-domain-detail", { "without-gallery": !gallery }], [
            ...(gallery ? ["imageData"] : []),
            ...(details.length ? [fieldGroup("text", "min-w-0 grid grid-cols-2 gap-3", details)] : []),
          ]),
        ].filter(group => group.items.length);
      }
      if (fieldRanks.value) {
        const keys = orderedFields([...categories, ...(gallery ? ["imageData"] : []), ...textKeys]);
        return keys.length ? [fieldGroup("fields", "grid grid-cols-2 gap-3 xl:grid-cols-4", keys)] : [];
      }
      const legacyText = [...textKeys, ...detailCustomProductFields.value.map(field => field.key)];
      const layout = [];
      if (categories.length) layout.push(fieldGroup("classification", "mb-5 grid grid-cols-2 gap-3 xl:grid-cols-4", categories));
      if (gallery || legacyText.length) {
        layout.push(fieldGroup("basics", ["product-base-readonly-layout", { "without-gallery": !gallery }], [
          ...(gallery ? ["imageData"] : []),
          ...(legacyText.length ? [fieldGroup("text", "min-w-0 grid grid-cols-2 gap-3", legacyText)] : []),
        ]));
      }
      return layout;
    });

    const detailSizeLayout = computed(() => {
      const keys = orderedFields(SIZE_FIELD_KEYS.filter(detailFieldVisible));
      if (!keys.length) return [];
      const fieldsClass = "grid min-w-0 grid-cols-3 content-start gap-2.5";
      if (fieldRanks.value) return [fieldGroup("fields", fieldsClass, keys)];
      const image = keys.includes("sizeImage");
      return [fieldGroup("size", ["grid grid-cols-1 items-stretch gap-4", { "min-[1100px]:grid-cols-[210px_minmax(0,1fr)]": image }], [
        ...(image ? ["sizeImage"] : []),
        fieldGroup("fields", fieldsClass, keys.filter(key => key !== "sizeImage")),
      ])];
    });

    const detailPriceLayout = computed(() => {
      const factor = context.PRODUCT_PRICE_FACTOR_FIELD_KEYS || [];
      const automatic = context.PRODUCT_AUTO_PRICE_FIELD_KEYS || [];
      const manual = context.PRODUCT_PRICE_APPROVED_FIELD_KEYS || [];
      const text = context.PRODUCT_PRICE_TEXT_FIELD_KEYS || [];
      const keys = orderedFields([...factor, ...automatic, ...manual, ...text].filter(detailFieldVisible));
      if (!keys.length) return [];
      if (fieldRanks.value) return [fieldGroup("fields", "grid grid-cols-2 gap-3 py-3 lg:grid-cols-4", keys)];
      const numericRowClass = "grid grid-cols-7 gap-3 py-3";
      const numericRow = (key, fields) => fieldGroup(key, numericRowClass, [
        `${key}Label`,
        ...fields.map(field => fieldGroup(field, "", detailFieldVisible(field) ? [field] : [])),
      ]);
      const layout = [];
      if (factor.some(detailFieldVisible)) layout.push(numericRow("factor", factor));
      if (automatic.some(detailFieldVisible)) layout.push(numericRow("auto", automatic));
      if (manual.some(detailFieldVisible)) {
        layout.push(fieldGroup("approved", numericRowClass, [
          fieldGroup("bom", "", ["approvedLabel", ...manual.filter(key => key === "priceInfo.bomPrice" && detailFieldVisible(key))]),
          fieldGroup("a0", "", []),
          fieldGroup("a1", "self-end", manual.filter(key => key === "priceInfo.a1Approved" && detailFieldVisible(key))),
        ]));
      }
      if (text.some(detailFieldVisible)) layout.push(fieldGroup("text", "grid grid-cols-2 gap-3 py-3", text.filter(detailFieldVisible)));
      return layout;
    });

    const detailParameterColumns = computed(() => {
      const allColumns = context.selectedProductParameterColumns.value;
      const columns = orderedFields(allColumns.filter(column => detailFieldVisible(parameterFieldKey(column))), parameterFieldKey);
      if (columns.length !== 2 || columns.length === allColumns.length || !context.productParameterCompareEnabled.value) return columns;

      const compareRows = columns[0].rows.map(row => {
        const visibleText = Object.fromEntries(columns.map(column => [
          parameterValueKey(column), row[column.key].map(segment => segment.text).join(""),
        ]));
        return Object.fromEntries(context.buildParameterDiffRows(visibleText).map(field => [field.key, field.segments]));
      });
      return columns.map(column => {
        const key = parameterValueKey(column);
        return {
          ...column,
          rows: column.rows.map((row, index) => row.columnHasValue ? {
            ...row,
            [column.key]: context.parameterSensitiveSegmentsFromSegments(compareRows[index][key]),
          } : row),
        };
      });
    });
    function parameterValueKey(column) {
      return column.key.replace(/Segments$/, "");
    }

    function parameterFieldKey(column) {
      return `parameter.${parameterValueKey(column)}`;
    }
    const parameterGridStyle = computed(() => ({
      gridTemplateColumns: `repeat(${detailParameterColumns.value.length}, minmax(0, 1fr))`,
    }));
    const detailCertificateVisible = computed(() => (
      context.productDrawerHeavyReady.value && detailSectionAllowed("certificates") && detailFieldVisible("certificateInfo")
    ));
    const detailCommoditySummaryOnly = computed(() => productDomainCommoditySummaryOnly(domainSlug.value));
    const detailConfigured = computed(() => Boolean(fieldRanks.value));
    const detailEmpty = computed(() => Boolean((domainSlug.value || detailConfigured.value)
      && context.selectedProduct.value && context.productDrawerHeavyReady.value
      && !detailSections.value.length && !detailCertificateVisible.value));

    function detailBasicFieldValue(key) {
      const product = context.selectedProduct.value;
      return productMaterialDisplayValue(key === "kingdeeCode" ? context.productCode(product) : product?.[key]);
    }

    function detailStatusBadge(fieldKey) {
      const product = context.selectedProduct.value;
      if (fieldKey === "lifecycle") return {
        text: context.productLifecycleOf(product),
        className: context.productLifecycleBadgeClass(product),
      };
      const text = context.normalizeProductAttribute(product?.productAttribute);
      return { text, className: PRODUCT_ATTRIBUTE_BADGE_CLASSES[text] };
    }

    function detailPriceValue(key) {
      const field = key.slice("priceInfo.".length);
      const product = context.selectedProduct.value;
      return field.endsWith("Auto")
        ? context.formatMoney(context.productAutoPriceInfo(product)[field])
        : context.productPriceInfo(product)[field];
    }

    const detailSections = computed(() => {
      const product = context.selectedProduct.value;
      const sections = [...(context.productDrawerViewSections.value || [])];
      if ((domainSlug.value === "software" || fieldRanks.value?.has("status")) && product
        && detailFieldVisible("status") && !sections.some(section => section.anchor === "base" && section.title === "基础资料")) {
        sections.unshift({ title: "基础资料", icon: Package, anchor: "base" });
      }
      return sections
        .map(section => {
          if (section.anchor === "custom") {
            return {
              ...section,
              items: detailCustomProductFields.value.map(field => [
                field.label,
                context.productCustomFieldValue(product, field.key),
              ]),
            };
          }
          if (["documents", "instructions"].includes(section.anchor)) {
            return {
              ...section,
              items: orderedFields(
                (section.items || []).filter(item => detailFieldVisible(documentFieldKey(item))),
                documentFieldKey,
              ),
            };
          }
          if (section.anchor === "developmentVersions") {
            return {
              ...section,
              items: orderedFields([
                ...(section.items || []).filter(field => detailFieldVisible(field.key)),
                ...(section.testFilesVisible && detailFieldVisible("testFiles") ? [{ key: "testFiles" }] : []),
              ], field => field.key),
            };
          }
          if (section.type === "commodity" && domainSlug.value) return { ...section, anchor: "commodity" };
          return section;
        })
        .filter(section => {
          if (!detailSectionAllowed(section.anchor)) return false;
          if (section.title === "基础资料") return Boolean(detailBaseLayout.value.length);
          if (section.type === "materialFiles") return detailFieldVisible(section.fieldKey);
          if (section.anchor === "developmentVersions") return Boolean(section.items.length);
          if (section.anchor === "custom") return Boolean(detailCustomProductFields.value.length);
          if (section.anchor === "parameters") return Boolean(detailParameterColumns.value.length);
          if (section.type === "commodity") return detailFieldVisible("commodityInfo");
          if (section.type === "sizePackaging") return Boolean(detailSizeLayout.value.length);
          if (section.type === "otherInfo") return section.items.some(item => detailFieldVisible(item[2]));
          if (section.anchor === "price") return Boolean(detailPriceLayout.value.length);
          if (["documents", "instructions"].includes(section.anchor)) return Boolean(section.items?.length);
          return true;
        });
    });

    function documentFieldKey(item) {
      return item.kind === "attachment" ? item.key : `documentUrls.${item.key}`;
    }

    function detailMaterialFiles(key) {
      const files = context.selectedProduct.value?.[key];
      return Array.isArray(files) ? files.filter(file => file?.url) : [];
    }

    watch([config, () => context.selectedProduct.value?.id, () => detailParameterColumns.value.map(column => column.key).join(",")], () => {
      if (context.productParameterSelectionColumnKey.value || context.productParameterPreviewHoverId.value) {
        context.closeInlineProductParameterPreview();
      }
    });

    watch(
      () => [...new Set([
        ...detailSections.value.map(section => section.anchor),
        ...(detailCertificateVisible.value ? ["certificates"] : []),
      ])],
      anchors => emit("section-anchors-change", anchors),
      { immediate: true, flush: "post" },
    );

    return {
      ...context,
      detailSections,
      detailFieldVisible,
      detailCustomProductFields,
      productDomain,
      detailBaseLayout,
      detailSizeLayout,
      detailPriceLayout,
      detailParameterColumns,
      parameterGridStyle,
      detailCertificateVisible,
      detailCommoditySummaryOnly,
      detailConfigured,
      detailEmpty,
      detailFieldOrder: computed(() => config.value.fieldOrder || null),
      detailBasicFieldValue,
      detailStatusBadge,
      detailPriceValue,
      detailMaterialFiles,
      CATEGORY_LABELS,
      BASIC_TEXT_LABELS,
      PRODUCT_STATUS_FIELD_LABELS,
      PRICE_LABELS,
      PRICE_GROUP_LABELS,
      PRODUCT_MATERIAL_MISSING_TEXT,
      productMaterialDisplayValue,
    };
  },
};
</script>

<template>
                <div class="flex flex-col gap-4">
                  <section v-for="section in detailSections" :key="section.title" :data-product-drawer-section="section.anchor" class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
                    <div class="mb-4 flex items-center justify-between gap-3">
                      <div class="flex items-center gap-2">
                        <div class="h-3.5 w-1 rounded-sm bg-blue-600"></div>
                        <component :is="section.icon" class="h-4 w-4 text-blue-600" />
                        <h4 class="text-[15px] font-semibold text-gray-900">{{ section.title }}</h4>
                      </div>
                      <div v-if="section.type === 'parameters'" class="flex shrink-0 items-center gap-2">
                        <button
                          v-if="detailParameterColumns.length > 1"
                          type="button"
                          role="switch"
                          :aria-checked="productParameterCompareEnabled"
                          class="inline-flex h-7 items-center gap-2 rounded-md border px-2.5 text-xs font-semibold transition-colors"
                          :class="productParameterCompareEnabled ? 'border-blue-300 bg-blue-50 text-blue-700' : 'border-slate-200 bg-white text-slate-500 hover:border-blue-200 hover:text-blue-700'"
                          @click.stop="toggleProductParameterCompare"
                        >
                          <span>对比</span>
                          <span class="relative h-4 w-7 rounded-full transition-colors" :class="productParameterCompareEnabled ? 'bg-blue-600' : 'bg-slate-300'">
                            <span class="absolute top-0.5 h-3 w-3 rounded-full bg-white shadow-sm transition-all" :style="{ left: productParameterCompareEnabled ? '14px' : '2px' }"></span>
                          </span>
                        </button>
                        <button
                          v-if="!desktopProductListReadonly && canManageParameterManagement"
                          type="button"
                          class="inline-flex h-7 items-center justify-center rounded-md border border-blue-200 bg-blue-50 px-3 text-xs font-semibold text-blue-700 transition-colors hover:border-blue-300 hover:bg-blue-100"
                          @click.stop="openProductParameterEdit(selectedProduct)"
                        >
                          编辑参数
                        </button>
                      </div>
                    </div>
                    <DetailFieldLayout v-if="section.title === '基础资料'" :layout="detailBaseLayout">
                      <template #default="{ fieldKey }">
                        <label v-if="desktopDomainDetail && CATEGORY_LABELS[fieldKey]" class="field-label min-w-0">
                          <span>{{ CATEGORY_LABELS[fieldKey] }}</span>
                          <input :value="detailBasicFieldValue(fieldKey)" :title="detailBasicFieldValue(fieldKey)" readonly />
                        </label>
                        <div v-else-if="CATEGORY_LABELS[fieldKey]" class="product-category-radio-panel product-archive-readonly-field">
                          <div class="product-category-radio-title">{{ CATEGORY_LABELS[fieldKey] }}</div>
                          <div class="product-category-radio-options">
                            <button type="button" class="product-category-radio-option is-selected" disabled>{{ productMaterialDisplayValue(selectedProduct?.[fieldKey]) }}</button>
                          </div>
                        </div>
                        <ProductArchiveProductGallery
                          v-else-if="fieldKey === 'imageData'"
                          class="product-base-readonly-gallery"
                          :class="{ 'col-span-2': detailConfigured && !desktopDomainDetail }"
                          :product="selectedProduct"
                          @preview="openProductImagePreview"
                        />
                        <label v-else-if="BASIC_TEXT_LABELS[fieldKey]" class="field-label">
                          <span>{{ BASIC_TEXT_LABELS[fieldKey] }}</span>
                          <input :value="detailBasicFieldValue(fieldKey)" readonly />
                        </label>
                        <div v-else-if="desktopDomainDetail && PRODUCT_STATUS_FIELD_LABELS[fieldKey]" class="field-label min-w-0">
                          <span>{{ PRODUCT_STATUS_FIELD_LABELS[fieldKey] }}</span>
                          <div>
                            <span class="inline-flex min-h-[26px] items-center rounded-md border px-2.5 text-xs font-semibold" :class="detailStatusBadge(fieldKey).className">{{ detailStatusBadge(fieldKey).text }}</span>
                          </div>
                        </div>
                        <div v-else-if="fieldKey === 'productAttribute'" class="field-label product-lifecycle-inline col-span-2 product-archive-readonly-field">
                          <span>产品属性</span>
                          <div class="product-lifecycle-options">
                            <button
                              v-for="option in PRODUCT_ATTRIBUTE_OPTIONS"
                              :key="option"
                              type="button"
                              class="product-lifecycle-option"
                              :class="{ 'is-selected': normalizeProductAttribute(selectedProduct?.productAttribute) === option }"
                              disabled
                            >
                              {{ option }}
                            </button>
                          </div>
                        </div>
                        <div v-else-if="fieldKey === 'lifecycle'" class="field-label product-lifecycle-inline col-span-2 product-archive-readonly-field">
                          <span>生命周期</span>
                          <div class="product-lifecycle-options">
                            <button
                              v-for="option in PRODUCT_LIFECYCLE_OPTIONS"
                              :key="option"
                              type="button"
                              class="product-lifecycle-option"
                              :class="{ 'is-selected': productLifecycleOf(selectedProduct) === option }"
                              disabled
                            >
                              {{ option }}
                            </button>
                          </div>
                        </div>
                        <label v-else-if="fieldKey === 'configInfo'" class="field-label">
                          <span>配置信息</span>
                          <textarea v-product-auto-textarea :value="productMaterialDisplayValue(selectedProduct?.configInfo)" rows="1" class="product-compact-textarea" readonly />
                        </label>
                        <ProductArchiveOptionalSummary
                          v-else-if="fieldKey === 'optionalProducts' && desktopDomainDetail"
                          :groups="selectedProduct?.optionalGroups"
                          :expanded="productOptionalDrawerOpen"
                          @open="openProductOptionalDrawer"
                        />
                        <div v-else-if="fieldKey === 'optionalProducts'" class="field-label col-span-2">
                          <span>选配件</span>
                          <ProductArchiveOptionalGroups
                            :model-value="optionalGroupsForDisplay(selectedProduct)"
                            readonly
                            :selected-mode-only="developmentVersionsDesktop"
                            @open-product="openOptionalProduct"
                          />
                        </div>
                        <label v-else class="field-label">
                          <span>{{ detailCustomProductFields.find(field => field.key === fieldKey)?.label }}</span>
                          <input :value="productMaterialDisplayValue(productCustomFieldValue(selectedProduct, fieldKey))" readonly />
                        </label>
                      </template>
                    </DetailFieldLayout>
                    <DetailFieldLayout v-else-if="section.type === 'sizePackaging'" :layout="detailSizeLayout">
                      <template #default="{ fieldKey }">
                        <ProductArchiveSizeImage
                          v-if="fieldKey === 'sizeImage'"
                          :product="selectedProduct"
                          @preview="openProductImagePreview"
                        />
                        <label v-else-if="fieldKey === 'packageInfo'" class="field-label">
                          <span>包装方式</span>
                          <textarea v-product-auto-textarea :value="productMaterialDisplayValue(selectedProduct?.packageInfo)" rows="1" class="product-compact-textarea" readonly />
                        </label>
                        <label v-else-if="fieldKey === 'grossWeight'" class="field-label">
                          <span>产品毛重(kg)</span>
                          <div class="flex items-center rounded-md border border-slate-200 bg-slate-50">
                            <input :value="productMaterialDisplayValue(selectedProduct?.grossWeight)" readonly class="min-w-0 flex-1 border-0 bg-transparent px-2.5 py-2 text-sm outline-none" />
                            <span class="pr-2.5 text-xs font-semibold text-slate-400">kg</span>
                          </div>
                        </label>
                        <label v-else-if="fieldKey === 'netWeight'" class="field-label">
                          <span>产品净重(kg)</span>
                          <div class="flex items-center rounded-md border border-slate-200 bg-slate-50">
                            <input :value="productMaterialDisplayValue(selectedProduct?.netWeight)" readonly class="min-w-0 flex-1 border-0 bg-transparent px-2.5 py-2 text-sm outline-none" />
                            <span class="pr-2.5 text-xs font-semibold text-slate-400">kg</span>
                          </div>
                        </label>
                        <label v-else-if="fieldKey === 'packageSize'" class="field-label col-span-3">
                          <span>包装尺寸(长*宽*高)</span>
                          <div class="flex min-w-0 items-center gap-1.5">
                            <div class="flex min-w-0 flex-1 items-center rounded-md border border-slate-200 bg-slate-50">
                              <input :value="productMaterialDisplayValue(productPackageSize(selectedProduct).length)" readonly aria-label="包装长度" class="min-w-0 flex-1 border-0 bg-transparent px-2.5 py-2 text-sm outline-none" />
                              <span class="pr-2 text-xs font-semibold text-slate-400">cm</span>
                            </div>
                            <span class="shrink-0 text-sm font-bold text-slate-400">×</span>
                            <div class="flex min-w-0 flex-1 items-center rounded-md border border-slate-200 bg-slate-50">
                              <input :value="productMaterialDisplayValue(productPackageSize(selectedProduct).width)" readonly aria-label="包装宽度" class="min-w-0 flex-1 border-0 bg-transparent px-2.5 py-2 text-sm outline-none" />
                              <span class="pr-2 text-xs font-semibold text-slate-400">cm</span>
                            </div>
                            <span class="shrink-0 text-sm font-bold text-slate-400">×</span>
                            <div class="flex min-w-0 flex-1 items-center rounded-md border border-slate-200 bg-slate-50">
                              <input :value="productMaterialDisplayValue(productPackageSize(selectedProduct).height)" readonly aria-label="包装高度" class="min-w-0 flex-1 border-0 bg-transparent px-2.5 py-2 text-sm outline-none" />
                              <span class="pr-2 text-xs font-semibold text-slate-400">cm</span>
                            </div>
                            <span class="shrink-0 text-sm font-bold text-slate-400">=</span>
                            <output class="flex h-[38px] min-w-[74px] shrink-0 items-center justify-center rounded-md border border-slate-200 bg-slate-50 px-2 text-sm font-semibold text-slate-700">{{ productMaterialDisplayValue(productPackageVolume(selectedProduct)) }}<span v-if="productPackageVolume(selectedProduct)" class="ml-1 text-xs text-slate-400">m³</span></output>
                          </div>
                        </label>
                        <label v-else-if="fieldKey === 'productSize'" class="field-label col-span-3">
                          <span>产品尺寸(长*宽*高)</span>
                          <div class="flex min-w-0 items-center gap-1.5">
                            <div class="flex min-w-0 flex-1 items-center rounded-md border border-slate-200 bg-slate-50">
                              <input :value="productMaterialDisplayValue(productSizeDimensions(selectedProduct).length)" readonly aria-label="产品长度" class="min-w-0 flex-1 border-0 bg-transparent px-2.5 py-2 text-sm outline-none" />
                              <span class="pr-2 text-xs font-semibold text-slate-400">cm</span>
                            </div>
                            <span class="shrink-0 text-sm font-bold text-slate-400">×</span>
                            <div class="flex min-w-0 flex-1 items-center rounded-md border border-slate-200 bg-slate-50">
                              <input :value="productMaterialDisplayValue(productSizeDimensions(selectedProduct).width)" readonly aria-label="产品宽度" class="min-w-0 flex-1 border-0 bg-transparent px-2.5 py-2 text-sm outline-none" />
                              <span class="pr-2 text-xs font-semibold text-slate-400">cm</span>
                            </div>
                            <span class="shrink-0 text-sm font-bold text-slate-400">×</span>
                            <div class="flex min-w-0 flex-1 items-center rounded-md border border-slate-200 bg-slate-50">
                              <input :value="productMaterialDisplayValue(productSizeDimensions(selectedProduct).height)" readonly aria-label="产品高度" class="min-w-0 flex-1 border-0 bg-transparent px-2.5 py-2 text-sm outline-none" />
                              <span class="pr-2 text-xs font-semibold text-slate-400">cm</span>
                            </div>
                            <span class="shrink-0 text-sm font-bold text-slate-400">=</span>
                            <output class="flex h-[38px] min-w-[74px] shrink-0 items-center justify-center rounded-md border border-slate-200 bg-slate-50 px-2 text-sm font-semibold text-slate-700">{{ productMaterialDisplayValue(productSizeVolume(selectedProduct)) }}<span v-if="productSizeVolume(selectedProduct)" class="ml-1 text-xs text-slate-400">m³</span></output>
                          </div>
                        </label>
                      </template>
                    </DetailFieldLayout>
                    <div v-else-if="section.type === 'commodity'">
                      <ProductArchiveCommodityFields
                        :product="selectedProduct"
                        :editing="false"
                        :product-domain="productDomain"
                        :summary-only="detailCommoditySummaryOnly"
                      />
                    </div>
                    <ProductArchiveOtherInfoFields
                      v-else-if="section.type === 'otherInfo'"
                      :product="selectedProduct"
                      :editing="false"
                      :is-field-visible="detailFieldVisible"
                      :field-order="detailFieldOrder"
                    />
                    <div v-else-if="section.type === 'parameters'" class="relative" @mouseleave="closeInlineProductParameterPreview">
                      <div class="grid gap-4" :style="parameterGridStyle">
                        <h5 v-for="column in detailParameterColumns" :key="`${column.key}-inline-head`" class="flex items-center justify-between gap-2 text-sm font-bold text-slate-900">
                          <span>{{ column.label }}</span>
                          <button
                            type="button"
                            class="inline-flex h-6 shrink-0 items-center justify-center rounded-md border border-blue-200 bg-blue-50 px-2 text-xs font-semibold text-blue-700 transition-colors hover:border-blue-300 hover:bg-blue-100"
                            :title="`复制${column.label}`"
                            @click.stop="copyProductParameterColumn(column)"
                          >
                            复制
                          </button>
                        </h5>
                      </div>
                      <div class="relative mt-2">
                        <div class="pointer-events-none absolute inset-0 grid gap-4" :style="parameterGridStyle">
                          <div v-for="column in detailParameterColumns" :key="`${column.key}-inline-frame`" class="rounded-lg border border-slate-200 bg-white"></div>
                        </div>
                        <div class="relative">
                          <div v-if="selectedProductParameterRows.length" class="grid gap-x-4 py-2.5 text-sm font-medium leading-6 text-slate-800" :style="parameterGridStyle">
                            <template v-for="(column, columnIndex) in detailParameterColumns" :key="`${column.key}-inline-column`">
                              <div
                                v-for="(row, rowIndex) in column.rows"
                                :key="`${row.id}-${column.key}-inline`"
                                class="min-h-[32px] px-3 py-0.5 transition-colors"
                                :class="[productParameterHoverClass(row), productParameterSelectionColumnKey && productParameterSelectionColumnKey !== column.key ? 'select-none' : 'select-text']"
                                :style="{ gridColumn: String(columnIndex + 1), gridRow: String(rowIndex + 1) }"
                                @mouseenter="showProductParameterNoteTooltip($event, row)"
                                @mousemove="moveProductParameterNoteTooltip($event, row)"
                                @mousedown="productParameterSelectionColumnKey = column.key"
                              >
                                <span class="font-semibold">{{ productParameterRowPrefix(row) }} </span>
                                <span
                                  v-for="(segment, segmentIndex) in row[column.key]"
                                  :key="`${row.id}-${column.key}-${segmentIndex}-inline`"
                                  :class="productParameterDiffClass(detailParameterColumns.length > 1 ? segment : { ...segment, diff: false })"
                                >{{ segment.text }}</span>
                              </div>
                            </template>
                          </div>
                          <div v-else class="grid min-h-[112px] gap-4 text-sm font-medium text-slate-400" :style="parameterGridStyle">
                            <div v-for="column in detailParameterColumns" :key="`${column.key}-inline-empty`" class="flex items-center justify-center px-3 text-center">
                              {{ productParameterEmptyText(selectedProduct?.id, `暂无${column.label}`) }}
                            </div>
                          </div>
                        </div>
                      </div>
                    </div>
                    <div v-else-if="section.title === '价格信息'" class="divide-y divide-slate-100">
                      <DetailFieldLayout :layout="detailPriceLayout">
                        <template #default="{ fieldKey }">
                          <div v-if="PRICE_GROUP_LABELS[fieldKey]" class="text-xs font-semibold text-slate-500" :class="fieldKey === 'approvedLabel' ? 'mb-3' : 'pt-1'">
                            {{ PRICE_GROUP_LABELS[fieldKey] }}
                          </div>
                          <label v-else-if="PRICE_LABELS[fieldKey]" class="field-label">
                            <span>{{ PRICE_LABELS[fieldKey] }}</span>
                            <input :value="detailPriceValue(fieldKey)" readonly />
                          </label>
                          <div v-else-if="fieldKey === 'priceInfo.bomLink'" class="rounded-md border border-slate-100 bg-slate-50/70 p-3">
                            <label class="field-label">
                              <span class="flex items-center justify-between gap-2">
                                <span>BOM链接</span>
                                <div v-if="productDocumentActionAvailable(productBomLinkValue(selectedProduct))" class="flex shrink-0 items-center justify-end gap-2">
                                  <button type="button" class="inline-flex h-7 w-[74px] shrink-0 items-center justify-center rounded-md border border-blue-100 bg-blue-50 px-2 text-[12px] font-bold text-blue-600 transition-colors hover:bg-blue-100" @click="copyProductBomLink(selectedProduct)">{{ productDocumentCopyButtonText('priceInfo.bomLink') }}</button>
                                  <a :href="productBomLinkValue(selectedProduct)" target="_blank" rel="noopener noreferrer" class="inline-flex h-7 shrink-0 items-center rounded-md border border-emerald-100 bg-emerald-50 px-2 text-[12px] font-bold text-emerald-600 transition-colors hover:bg-emerald-100">打开网站</a>
                                </div>
                              </span>
                              <input :value="productBomLinkValue(selectedProduct)" readonly placeholder="请输入网址" />
                            </label>
                          </div>
                          <div v-else-if="fieldKey === 'priceInfo.costDescription'" class="field-label">
                            <span>成本说明</span>
                            <div class="min-h-[34px] max-h-[150px] overflow-y-auto whitespace-pre-wrap break-words rounded-md border border-slate-200 bg-slate-50 px-2 py-1.5 text-sm leading-6 text-slate-700">{{ productPriceInfo(selectedProduct).costDescription || '-' }}</div>
                          </div>
                        </template>
                      </DetailFieldLayout>
                    </div>
                    <div v-else-if="section.type === 'developmentVersions'">
                      <template v-for="field in section.items" :key="field.key">
                        <ProductArchiveMaterialFiles v-if="field.key === 'testFiles'" :files="detailMaterialFiles(field.key)" label="测试文件" show-label class="px-2 py-3" />
                        <ProductArchiveDevelopmentVersions v-else :key="`${selectedProduct.id}-${field.kind}`" :product-id="selectedProduct.id" :kind="field.kind" :label="field.label" :initially-open="developmentVersionKind === field.kind" />
                      </template>
                    </div>
                    <ProductArchiveMaterialFiles v-else-if="section.type === 'materialFiles'" :files="detailMaterialFiles(section.fieldKey)" :label="section.title" />
                    <div v-else-if="section.type === 'links'" class="grid grid-cols-3 gap-3">
                      <template v-for="item in section.items" :key="item.key">
                      <ProductArchiveIntroductionVideo v-if="item.kind === 'attachment'" :video="selectedProduct?.introductionVideo" />
                      <div v-else class="min-w-0 rounded-md border border-slate-100 bg-slate-50/70 p-3">
                        <div class="field-label">
                          <div class="flex items-center justify-between gap-2 text-xs font-bold text-slate-500" :class="{ 'flex-wrap': developmentVersionsDesktop && section.anchor === 'instructions' }">
                            <span>{{ item.label }}</span>
                            <div v-if="productDocumentActionAvailable(item.url)" class="flex shrink-0 items-center justify-end gap-2" :class="{ 'max-w-full flex-wrap': developmentVersionsDesktop && section.anchor === 'instructions' }">
                            <ProductArchiveManualQr v-if="developmentVersionsDesktop && section.anchor === 'instructions'" :url="item.url" :label="item.label" />
                            <button
                              type="button"
                              class="inline-flex h-7 w-[74px] shrink-0 items-center justify-center rounded-md border border-blue-100 bg-blue-50 px-2 text-[12px] font-bold text-blue-600 transition-colors hover:bg-blue-100"
                              @click="copyProductDocumentUrl(selectedProduct, item.key)"
                            >
                              {{ productDocumentCopyButtonText(item.key) }}
                            </button>
                            <a
                              :href="item.url"
                              target="_blank"
                              rel="noopener noreferrer"
                              class="inline-flex h-7 shrink-0 items-center rounded-md border border-emerald-100 bg-emerald-50 px-2 text-[12px] font-bold text-emerald-600 transition-colors hover:bg-emerald-100"
                            >
                              打开网站
                            </a>
                          </div>
                          </div>
                          <input :value="productMaterialDisplayValue(item.url)" :aria-label="`${item.label}网址`" readonly />
                        </div>
                      </div>
                      </template>
                    </div>
                    <dl v-else class="grid grid-cols-3 gap-x-10">
                      <div v-for="[label, value] in section.items" :key="label" class="border-b border-gray-50 py-2">
                        <dt class="mb-0.5 text-xs font-semibold text-gray-400">{{ label }}</dt>
                        <dd class="min-w-0 break-words text-sm font-medium leading-5 text-gray-800">{{ productMaterialDisplayValue(value) }}</dd>
                      </div>
                    </dl>
                  </section>
                  <section v-if="detailCertificateVisible" data-product-drawer-section="certificates" class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
	                    <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
	                      <div class="flex min-w-0 flex-wrap items-center gap-3">
	                        <div class="flex items-center gap-2">
	                          <div class="h-3.5 w-1 rounded-sm bg-blue-600"></div>
	                          <FileBadge class="h-4 w-4 text-blue-600" />
	                          <h4 class="text-[15px] font-semibold text-gray-900">相关证书</h4>
	                        </div>
	                        <div class="flex flex-wrap items-center gap-2">
	                          <button
	                            v-for="tab in productRelatedCertificateTabs(selectedProduct)"
	                            :key="tab.id"
	                            type="button"
	                            class="inline-flex h-8 items-center gap-1.5 rounded-md border px-3 text-xs font-semibold transition-colors"
	                            :class="activeProductRelatedCertificateTab(selectedProduct) === tab.id ? 'border-blue-600 bg-blue-600 text-white shadow-sm' : 'border-slate-200 bg-white text-slate-600 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700'"
	                            @click="setProductRelatedCertificateTab(tab.id)"
	                          >
	                            <span>{{ tab.label }}</span>
	                            <span class="text-[11px] opacity-80">{{ tab.count }}</span>
	                          </button>
	                        </div>
	                      </div>
	                      <div v-if="!desktopProductListReadonly && canManageCertificateManagement" class="flex shrink-0 items-center gap-2">
	                        <button
	                          type="button"
	                          class="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white transition-colors hover:bg-blue-700"
	                          @click="openRelatedCertificateCreate(selectedProduct)"
	                        >
	                          <Plus class="h-3.5 w-3.5" />新增证书
	                        </button>
	                        <button
	                          type="button"
	                          class="inline-flex h-8 items-center gap-1.5 rounded-md border border-blue-200 bg-blue-50 px-3 text-xs font-semibold text-blue-700 transition-colors hover:border-blue-300 hover:bg-blue-100"
	                          @click="openRelatedCertificateBind(selectedProduct)"
	                        >
	                          <Layers class="h-3.5 w-3.5" />绑定现有证书
	                        </button>
	                      </div>
	                    </div>
                    <div class="overflow-hidden rounded-md border border-slate-200">
                      <div class="grid grid-cols-[52px_minmax(0,1.25fr)_150px_130px_120px_minmax(180px,0.9fr)] bg-slate-50 text-xs font-semibold text-slate-500">
                        <div class="border-r border-slate-200 px-3 py-2 text-center">序号</div>
                        <div class="border-r border-slate-200 px-3 py-2">证书名称</div>
                        <div class="border-r border-slate-200 px-3 py-2 text-center">证书编号</div>
                        <div class="border-r border-slate-200 px-3 py-2 text-center">证书类型</div>
                        <div class="border-r border-slate-200 px-3 py-2 text-center">过期时间</div>
                        <div class="px-3 py-2">附件</div>
                      </div>
                      <div
                        v-for="(certificate, index) in productRelatedCertificateRows(selectedProduct)"
                        :key="certificate.id"
                        class="grid cursor-pointer grid-cols-[52px_minmax(0,1.25fr)_150px_130px_120px_minmax(180px,0.9fr)] border-t border-slate-100 text-sm text-slate-700 transition-colors hover:bg-blue-50/40"
                        @click="openOverlayCertificateDrawer('view', certificate, selectedProduct?.id)"
                      >
                        <div class="border-r border-slate-100 px-3 py-2 text-center text-xs font-semibold text-slate-400">{{ index + 1 }}</div>
                        <div class="min-w-0 border-r border-slate-100 px-3 py-2">
                          <div class="truncate font-semibold text-slate-900" :title="certificate.name">{{ certificate.name || '-' }}</div>
                        </div>
                        <div class="border-r border-slate-100 px-3 py-2 text-center font-mono text-xs text-slate-600">{{ certificate.id || '-' }}</div>
                        <div class="border-r border-slate-100 px-3 py-2 text-center text-xs font-semibold text-slate-500">{{ certificateMaterialType(certificate) }}</div>
                        <div class="border-r border-slate-100 px-3 py-2 text-center font-mono text-xs text-slate-500">{{ certificateExpireDateDisplay(certificate.expireDate) }}</div>
                        <div class="min-w-0 px-3 py-2">
                          <button
                            v-if="certificatePreviewKind(certificate)"
                            type="button"
                            class="block max-w-full truncate text-left text-xs font-semibold text-blue-600 transition-colors hover:text-blue-700"
                            :title="certificateAttachmentFullName(certificate)"
                            @click.stop="openCertificateAttachmentPreview(certificate)"
                          >
                            {{ certificateAttachmentDisplayName(certificate) }}
                          </button>
                          <span v-else class="text-xs font-medium text-slate-400">-</span>
                        </div>
                      </div>
                      <div v-if="!productRelatedCertificateRows(selectedProduct).length" class="border-t border-slate-100 py-10 text-center text-sm font-medium text-slate-400">{{ archiveDataLoading.certificates ? '正在加载证书...' : PRODUCT_MATERIAL_MISSING_TEXT }}</div>
                    </div>
                  </section>
                  <p v-if="detailEmpty" role="status" class="rounded-lg border border-gray-200 bg-white p-6 text-center text-sm text-slate-500">
                    此视图暂无可显示的详情字段
                  </p>
                </div>
</template>
