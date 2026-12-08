<script>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import {
  ArrowDown,
  ArrowUp,
  AlertCircle,
  Check,
  Edit3,
  Loader2,
  Package,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  X,
} from "@lucide/vue";
import { useProductArchiveApi } from '@/api';
import { useProductArchiveWorkspaceContext } from "./ProductArchiveWorkspaceContext_web";
import { vFloatingLayer } from "./floatingLayerDirective";

const COMMODITIES_API = "/api/product-archive/commodities/";
const PRODUCTS_API = "/api/product-archive/products/";
const COMMODITIES_PAGE_SIZE = 30;
const PARTNER_ATTRIBUTE_OPTIONS = ["主推", "次推", "备选", "待评估"];
const commodityAttributeOptions = domain => domain === "合作设备" ? PARTNER_ATTRIBUTE_OPTIONS : COMMODITY_ATTRIBUTE_OPTIONS;
const commodityAttributeDefault = domain => domain === "合作设备" ? "待评估" : "普通商品";
const COMMODITY_ATTRIBUTE_OPTIONS = ["经济型商品", "普通商品", "推荐商品", "性价比王", "明星商品"];
const COMMODITY_ATTRIBUTE_COLOR_SCHEMES = Object.freeze({
  主推: Object.freeze({ text: "#DC2626", background: "#FEE2E2" }),
  次推: Object.freeze({ text: "#2563EB", background: "#DBEAFE" }),
  备选: Object.freeze({ text: "#0F766E", background: "#CCFBF1" }),
  待评估: Object.freeze({ text: "#475569", background: "#F1F5F9" }),
  经济型商品: Object.freeze({ text: "#0F766E", background: "#CCFBF1" }),
  普通商品: Object.freeze({ text: "#475569", background: "#F1F5F9" }),
  推荐商品: Object.freeze({ text: "#2563EB", background: "#DBEAFE" }),
  性价比王: Object.freeze({ text: "#15803D", background: "#DCFCE7" }),
  明星商品: Object.freeze({ text: "#DC2626", background: "#FEE2E2" }),
});
const PRODUCT_ATTRIBUTE_OPTIONS = ["普通产品", "推荐产品", "流量产品", "明星产品"];

function clone(value) {
  return JSON.parse(JSON.stringify(value));
}

function text(value) {
  return String(value ?? "").trim();
}

function normalizeHexColor(value) {
  const color = text(value).toUpperCase();
  return /^#[0-9A-F]{6}$/.test(color) ? color : "";
}

function resolvedCommodityAttributeColors(attribute, apiTextColor = "", apiBackgroundColor = "") {
  const fallback = COMMODITY_ATTRIBUTE_COLOR_SCHEMES[text(attribute)]
    || COMMODITY_ATTRIBUTE_COLOR_SCHEMES["普通商品"];
  return {
    text: normalizeHexColor(apiTextColor) || fallback.text,
    background: normalizeHexColor(apiBackgroundColor) || fallback.background,
  };
}

function resolvedCommodityAttributeColor(attribute, apiColor = "") {
  return resolvedCommodityAttributeColors(attribute, apiColor).text;
}

function commodityAttributeBadgeStyle(attribute, apiTextColor = "", apiBackgroundColor = "") {
  const colors = resolvedCommodityAttributeColors(attribute, apiTextColor, apiBackgroundColor);
  return {
    color: colors.text,
    borderColor: `${colors.text}52`,
    backgroundColor: colors.background,
  };
}

function commodityAttributeChoiceStyle(attribute, selected) {
  const colors = resolvedCommodityAttributeColors(attribute);
  return {
    color: colors.text,
    borderColor: selected ? colors.text : `${colors.text}42`,
    backgroundColor: selected ? colors.background : `${colors.text}0A`,
    boxShadow: selected ? `0 0 0 1px ${colors.text}24` : "none",
  };
}

function localKey(prefix) {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;
}

function emptyOption() {
  return { id: null, key: localKey("commodity-option"), label: "", enabled: true, sortOrder: 0 };
}

function emptyField() {
  return {
    id: null,
    key: localKey("commodity-field"),
    name: "",
    fieldType: "single_select",
    required: true,
    enabled: true,
    options: [],
  };
}

function emptyEditor() {
  return {
    id: "",
    revision: "",
    name: "",
    shortName: "",
    status: "启用",
    commodityAttribute: "普通商品",
    fields: [],
    productIds: [],
    representativeProductId: null,
    representativeProductRestricted: false,
    products: [],
    productValues: {},
  };
}

function productPrimaryKey(row = {}) {
  const candidates = [row.id, row.productPk, row.productId, row.pk];
  for (const candidate of candidates) {
    const value = Number(candidate);
    if (Number.isInteger(value) && value > 0) return value;
  }
  return 0;
}

function commodityProductLabel(product) {
  const shortName = text(product?.shortName) || text(product?.name);
  const model = text(product?.model);
  return [shortName, model].filter(Boolean).join("_") || "-";
}

function normalizeProduct(row = {}) {
  const productPk = productPrimaryKey(row);
  const productAttribute = text(row.productAttribute ?? row.product_attribute);
  return {
    ...row,
    productPk,
    id: productPk,
    kingdeeCode: text(row.kingdeeCode),
    name: text(row.name),
    shortName: text(row.shortName),
    model: text(row.model),
    productDomain: text(row.productDomain),
    levelTwo: text(row.levelTwo),
    category: text(row.category),
    levelFour: text(row.levelFour),
    productAttribute: PRODUCT_ATTRIBUTE_OPTIONS.includes(productAttribute)
      ? productAttribute
      : "普通产品",
  };
}

function normalizeOption(option, index = 0) {
  const key = text(option?.key) || localKey("commodity-option");
  return {
    id: option?.id ?? null,
    key,
    label: text(option?.label || option?.value),
    enabled: option?.enabled !== false,
    sortOrder: Number.isFinite(Number(option?.sortOrder)) ? Number(option.sortOrder) : index,
  };
}

function normalizeField(field, index = 0) {
  const key = text(field?.key) || localKey("commodity-field");
  return {
    id: field?.id ?? null,
    key,
    name: text(field?.name || field?.label),
    fieldType: "single_select",
    required: true,
    enabled: field?.enabled !== false,
    sortOrder: Number.isFinite(Number(field?.sortOrder)) ? Number(field.sortOrder) : index,
    // Options are labels. Legacy disabled options are not shown and will be
    // physically removed the next time this commodity is saved.
    options: (Array.isArray(field?.options) ? field.options : [])
      .filter(option => option?.enabled !== false)
      .map(normalizeOption),
  };
}

function fieldDraftKey(field, index = 0) {
  return text(field?.id) || text(field?.key) || String(index);
}

function normalizeCommodity(row = {}) {
  const products = (Array.isArray(row.products) ? row.products : []).map(normalizeProduct);
  const productIds = (Array.isArray(row.productIds) ? row.productIds : products.map(item => item.productPk))
    .map(value => Number(value))
    .filter(value => Number.isInteger(value) && value > 0);
  const productValues = clone(row.products || []).reduce((result, product) => {
    const id = Number(product.productPk || product.id || 0);
    if (id > 0) result[String(id)] = { ...(product.commodityValues || {}) };
    return result;
  }, {});
  const fields = (Array.isArray(row.fields) ? row.fields : []).map(normalizeField);
  const rawRepresentativeProductId = Number(
    row.representativeProductId ?? row.representativeProduct?.id ?? 0,
  );
  const representativeProductId = Number.isInteger(rawRepresentativeProductId)
    && rawRepresentativeProductId > 0
    && productIds.includes(rawRepresentativeProductId)
    ? rawRepresentativeProductId
    : null;
  const representativeProduct = row.representativeProduct
    || products.find(product => product.productPk === representativeProductId)
    || null;
  const validOptionsByField = new Map(fields.map(field => [field.key, new Set(field.options.map(option => text(option.key)))]));
  Object.values(productValues).forEach(values => {
    if (!values || typeof values !== "object") return;
    fields.forEach(field => {
      const value = text(values[field.key]);
      if (value && !validOptionsByField.get(field.key)?.has(value)) delete values[field.key];
    });
  });
  const productDomain = text(row.productDomain ?? representativeProduct?.productDomain);
  const commodityAttribute = (row.commodityAttributeOptions || commodityAttributeOptions(productDomain)).includes(text(row.commodityAttribute))
    ? text(row.commodityAttribute)
    : commodityAttributeDefault(productDomain);
  const commodityAttributeColors = resolvedCommodityAttributeColors(
    commodityAttribute,
    row.commodityAttributeTextColor || row.commodityAttributeColor,
    row.commodityAttributeBackgroundColor,
  );
  return {
    id: Number(row.id || 0),
    revision: text(row.revision),
    name: text(row.name),
    shortName: text(row.shortName),
    status: text(row.status) || "启用",
    commodityAttribute,
    commodityAttributeColor: commodityAttributeColors.text,
    commodityAttributeTextColor: commodityAttributeColors.text,
    commodityAttributeBackgroundColor: commodityAttributeColors.background,
    fields,
    productIds: [...new Set(productIds)],
    representativeProductId,
    representativeProductRestricted: Boolean(row.representativeProductRestricted),
    productDomain: text(row.productDomain ?? representativeProduct?.productDomain),
    levelTwo: text(row.levelTwo ?? representativeProduct?.levelTwo),
    category: text(row.category ?? representativeProduct?.category),
    levelFour: text(row.levelFour ?? representativeProduct?.levelFour),
    imageThumb: text(row.imageThumb ?? representativeProduct?.imageThumb),
    products,
    productValues,
    updatedAt: text(row.updatedAt),
  };
}

export default {
  name: "ProductArchiveCommodityManagementPage",
  directives: { backdropDismiss: vBackdropDismiss, floatingLayer: vFloatingLayer },
  components: {
    ArrowDown,
    ArrowUp,
    AlertCircle,
    Check,
    Edit3,
    Loader2,
    Package,
    Plus,
    RefreshCw,
    Search,
    Trash2,
    X,
  },
  setup() {
    const { apiDelete, apiGet, apiPost, apiPut } = useProductArchiveApi();
    const context = useProductArchiveWorkspaceContext();
    const rows = ref([]);
    const products = ref([]);
    const keyword = ref("");
    const selectedProductDomain = ref("");
    const tablePage = ref(1);
    const tableScrollRef = ref(null);
    const loading = ref(false);
    const productsLoading = ref(false);
    const saving = ref(false);
    const error = ref("");
    const canManageFromServer = ref(false);
    const partnerAttributesSupported = ref(false);
    const editorOpen = ref(false);
    const editorMode = ref("create");
    const editor = reactive(emptyEditor());
    const editorSnapshot = ref("");
    const editorImageProductId = ref(0);
    const saveErrorDialog = reactive({
      open: false,
      title: "保存失败",
      message: "",
    });
    const productPickerOpen = ref(false);
    const productPickerKeyword = ref("");
    const productPickerInput = ref(null);
    const editorNameInput = ref(null);
    const productPickerSelectedOnly = ref(false);
    const deletePendingId = ref(0);
    const representativeProductTouched = ref(false);
    const requestSequence = ref(0);
    const fieldOptionDrafts = reactive({});
    const fieldOptionInputRefs = {};
    const optionRenameInput = ref(null);
    const optionRename = reactive({
      fieldKey: "",
      optionKey: "",
      draft: "",
      originalLabel: "",
      error: "",
    });
    const commodityImageErrors = reactive({});
    const tableDrag = { element: null, pointerId: null, startX: 0, scrollLeft: 0, moved: false };
    let suppressTableClickUntil = 0;

    const canView = computed(() => Boolean(context.canAccessCommodityManagement?.value ?? context.canAccessCommodityManagement));
    const canManage = computed(() => Boolean(
      canManageFromServer.value
      && (context.canManageCommodityManagement?.value ?? context.canManageCommodityManagement),
    ));
    const editorEditable = computed(() => Boolean(canManage.value && editorMode.value !== "view"));
    const editorDirty = computed(() => Boolean(
      editorOpen.value
      && editorSnapshot.value
      && (
        JSON.stringify(editor) !== editorSnapshot.value
        || Object.values(fieldOptionDrafts).some(value => Boolean(text(value)))
        || Boolean(
          optionRename.fieldKey
          && text(optionRename.draft) !== text(optionRename.originalLabel)
        )
      )
    ));
    const activeFields = computed(() => editor.fields.filter(field => field.enabled !== false));
    const selectedProductRows = computed(() => {
      const byId = new Map(products.value.map(row => [row.productPk, row]));
      editor.products.forEach(row => byId.set(row.productPk, row));
      return editor.productIds.map(id => byId.get(Number(id))).filter(Boolean);
    });
    const editorProductDomain = computed(() => {
      if (context.domainMaterialsScoped?.value) return context.moduleDomainName.value;
      if (editor.representativeProductRestricted && !representativeProductTouched.value) return editor.productDomain;
      const representative = selectedProductRows.value.find(row => row.productPk === Number(editor.representativeProductId))
        || selectedProductRows.value[0];
      return representative?.productDomain || editor.productDomain || "";
    });
    const editorAttributeOptions = computed(() => commodityAttributeOptions(editorProductDomain.value));
    const partnerAttributesPendingRelease = computed(() => editorProductDomain.value === "合作设备" && !partnerAttributesSupported.value);
    watch(editorAttributeOptions, options => {
      if (!options.includes(editor.commodityAttribute)) editor.commodityAttribute = commodityAttributeDefault(editorProductDomain.value);
    });
    const editorCoverProduct = computed(() => {
      const representativeProductId = Number(editor.representativeProductId || 0);
      const representativeProduct = products.value.find(row => Number(row.productPk) === representativeProductId)
        || selectedProductRows.value.find(row => Number(row.productPk) === representativeProductId);
      const representativeImage = text(representativeProduct?.imageThumb);
      return {
        id: representativeProduct?.productPk || Number(editor.id || 0),
        imageThumb: representativeImage || (
          editorImageProductId.value === representativeProductId ? text(editor.imageThumb) : ""
        ),
      };
    });
    const pickerRows = computed(() => {
      const term = text(productPickerKeyword.value).toLocaleLowerCase();
      const source = products.value.filter(row => {
        if (productPickerSelectedOnly.value && !editor.productIds.includes(row.productPk)) return false;
        if (!term) return true;
        return [row.name, row.shortName, row.model, row.kingdeeCode, row.productDomain, row.levelTwo, row.category, row.levelFour]
          .some(value => text(value).toLocaleLowerCase().includes(term));
      });
      return source.sort((left, right) => {
        const leftUnavailable = productBoundToOtherCommodity(left) ? 1 : 0;
        const rightUnavailable = productBoundToOtherCommodity(right) ? 1 : 0;
        const leftSelected = editor.productIds.includes(left.productPk) ? 0 : 1;
        const rightSelected = editor.productIds.includes(right.productPk) ? 0 : 1;
        return leftUnavailable - rightUnavailable
          || leftSelected - rightSelected
          || text(left.shortName || left.name).localeCompare(text(right.shortName || right.name), "zh-Hans-CN");
      });
    });
    const selectedProductCount = computed(() => editor.productIds.length);
    const commodityProductDomainOptions = computed(() => {
      const configured = context.productDomainOptions?.value ?? context.productDomainOptions ?? [];
      return [...new Set([
        ...(Array.isArray(configured) ? configured : []),
        ...rows.value.map(row => row.productDomain),
      ].map(text).filter(Boolean))];
    });
    const visibleRows = computed(() => (
      !context.domainMaterialsScoped?.value && selectedProductDomain.value
        ? rows.value.filter(row => row.productDomain === selectedProductDomain.value)
        : rows.value
    ));
    const tablePageCount = computed(() => Math.max(1, Math.ceil(visibleRows.value.length / COMMODITIES_PAGE_SIZE)));
    const pagedRows = computed(() => visibleRows.value.slice(
      (tablePage.value - 1) * COMMODITIES_PAGE_SIZE,
      tablePage.value * COMMODITIES_PAGE_SIZE,
    ));

    function stopTableDrag(event) {
      if (tableDrag.pointerId !== event?.pointerId) return;
      if (tableDrag.moved) suppressTableClickUntil = Date.now() + 250;
      tableDrag.element = null;
      tableDrag.pointerId = null;
      window.removeEventListener("pointermove", moveTableDrag);
      window.removeEventListener("pointerup", stopTableDrag, true);
      window.removeEventListener("pointercancel", stopTableDrag, true);
    }

    function startTableDrag(event) {
      if (event.button !== 0 || event.pointerType === "touch"
        || event.target?.closest?.('button,input,textarea,select,a,[contenteditable="true"]')) return;
      const element = event.currentTarget;
      if (element.scrollWidth <= element.clientWidth) return;
      tableDrag.element = element;
      tableDrag.pointerId = event.pointerId;
      tableDrag.startX = event.clientX;
      tableDrag.scrollLeft = element.scrollLeft;
      tableDrag.moved = false;
      window.addEventListener("pointermove", moveTableDrag, { passive: false });
      window.addEventListener("pointerup", stopTableDrag, true);
      window.addEventListener("pointercancel", stopTableDrag, true);
    }

    function moveTableDrag(event) {
      if (!tableDrag.element || event.pointerId !== tableDrag.pointerId) return;
      const distance = event.clientX - tableDrag.startX;
      if (!tableDrag.moved && Math.abs(distance) < 5) return;
      tableDrag.moved = true;
      event.preventDefault();
      tableDrag.element.scrollLeft = tableDrag.scrollLeft - distance;
    }

    function suppressDraggedTableClick(event) {
      if (Date.now() > suppressTableClickUntil) return;
      suppressTableClickUntil = 0;
      event.preventDefault();
      event.stopPropagation();
    }

    function scrollTableByKeyboard(event) {
      if (event.target !== event.currentTarget || !["ArrowLeft", "ArrowRight"].includes(event.key)) return;
      event.preventDefault();
      event.currentTarget.scrollLeft += event.key === "ArrowRight" ? 120 : -120;
    }

    function commodityImageKey(row = {}) {
      return `${Number(row.id || 0)}:${text(row.imageThumb)}`;
    }

    function commodityImageSrc(row = {}) {
      const source = text(row.imageThumb);
      return source && !commodityImageErrors[commodityImageKey(row)] ? source : "";
    }

    function handleCommodityImageError(row = {}) {
      commodityImageErrors[commodityImageKey(row)] = true;
    }

    function productAttributeFieldVisible(product) {
      // 商品编辑抽屉里的产品属性属于商品编辑流程；产品详情页的字段权限
      // 仍由 workspace 自己执行。编辑者必须能看到当前值，才能完成维护。
      if (editorEditable.value) return true;
      const checker = context.productFieldVisible;
      if (typeof checker !== "function") return true;
      return Boolean(checker("productAttribute", text(product?.productDomain)));
    }

    function productAttributeFieldEditable(product) {
      return Boolean(editorEditable.value && productPrimaryKey(product));
    }

    function productAttributeValue(product) {
      const value = text(product?.productAttribute);
      return PRODUCT_ATTRIBUTE_OPTIONS.includes(value) ? value : "普通产品";
    }

    function setProductAttribute(product, value) {
      if (!productAttributeFieldEditable(product)) return;
      const nextValue = text(value);
      if (!PRODUCT_ATTRIBUTE_OPTIONS.includes(nextValue)) return;
      const productPk = productPrimaryKey(product);
      let target = editor.products.find(row => productPrimaryKey(row) === productPk);
      if (!target) {
        const source = products.value.find(row => productPrimaryKey(row) === productPk);
        target = normalizeProduct(source || product);
        if (!target.productPk) return;
        editor.products.push(target);
      }
      target.productAttribute = nextValue;
    }

    const productAttributeColumnVisible = computed(() => {
      if (editorEditable.value) return true;
      if (selectedProductRows.value.length) {
        return selectedProductRows.value.some(productAttributeFieldVisible);
      }
      const checker = context.productGlobalFieldVisible;
      return typeof checker !== "function" || Boolean(checker("productAttribute"));
    });

    function formatError(caught) {
      return context.formatApiError?.(caught) || text(caught?.message) || "请求失败";
    }

    function replaceEditor(source) {
      clearOptionRename();
      const next = source ? normalizeCommodity(source) : emptyEditor();
      Object.keys(editor).forEach(key => delete editor[key]);
      Object.assign(editor, clone(next));
      editorImageProductId.value = Number(next.representativeProductId || 0);
      representativeProductTouched.value = false;
      Object.keys(fieldOptionDrafts).forEach(key => delete fieldOptionDrafts[key]);
      editor.fields.forEach((field, index) => {
        const key = fieldDraftKey(field, index);
        fieldOptionDrafts[key] = "";
      });
    }

    function setEditorSnapshot() {
      editorSnapshot.value = JSON.stringify(editor);
    }

    function openEditorError(message, title = "保存失败") {
      saveErrorDialog.title = title;
      saveErrorDialog.message = text(message) || "请求失败";
      saveErrorDialog.open = true;
    }

    function closeEditorError() {
      saveErrorDialog.open = false;
    }

    function toggleEditorStatus() {
      if (!editorEditable.value) return;
      editor.status = editor.status === "启用" ? "废弃" : "启用";
    }

    function forceCloseEditor() {
      editorOpen.value = false;
      productPickerOpen.value = false;
      deletePendingId.value = 0;
      closeEditorError();
      replaceEditor(null);
      editorSnapshot.value = "";
      context.setCommodityDraftDirty?.(false);
    }

    function requestCloseEditor() {
      context.requestNavigationWithDiscard(() => forceCloseEditor());
    }

    async function loadCommodities() {
      if (!canView.value) return;
      const sequence = ++requestSequence.value;
      loading.value = true;
      error.value = "";
      try {
        const response = await apiGet(COMMODITIES_API, { keyword: text(keyword.value) });
        if (sequence !== requestSequence.value) return;
        rows.value = (Array.isArray(response.items) ? response.items : []).map(normalizeCommodity);
        canManageFromServer.value = Boolean(response.canManage);
        partnerAttributesSupported.value = Array.isArray(response.commodityAttributeOptionsByDomain?.["合作设备"]);
      } catch (caught) {
        if (sequence === requestSequence.value) error.value = formatError(caught);
      } finally {
        if (sequence === requestSequence.value) loading.value = false;
      }
    }

    async function loadProducts() {
      if (products.value.length || productsLoading.value) return;
      productsLoading.value = true;
      try {
        const loaded = [];
        let page = 1;
        let totalPages = 1;
        do {
          const response = await apiGet(PRODUCTS_API, {
            page,
            pageSize: 500,
            forCommodityManagement: "1",
          });
          loaded.push(...(Array.isArray(response.items) ? response.items : []));
          totalPages = Math.max(1, Number(response.totalPages || 1));
          page += 1;
        } while (page <= totalPages && page < 100);
        products.value = loaded.map(normalizeProduct).filter(row => row.productPk > 0);
      } catch (caught) {
        openEditorError(`产品目录加载失败：${formatError(caught)}`, "加载失败");
      } finally {
        productsLoading.value = false;
      }
    }

    async function openProductPicker() {
      if (!editorEditable.value) return;
      await loadProducts();
      productPickerKeyword.value = "";
      productPickerSelectedOnly.value = false;
      productPickerOpen.value = true;
      await nextTick();
      productPickerInput.value?.focus?.();
    }

    function productSelected(productPk) {
      return editor.productIds.includes(Number(productPk));
    }

    function productBoundToOtherCommodity(product) {
      const commodityId = Number(product?.commodity?.id || 0);
      return commodityId > 0 && commodityId !== Number(editor.id || 0);
    }

    function toggleProduct(product) {
      const id = Number(product?.productPk || 0);
      if (!id || !editorEditable.value || productBoundToOtherCommodity(product)) return;
      if (productSelected(id)) {
        const remainingProductIds = editor.productIds.filter(value => Number(value) !== id);
        editor.productIds = remainingProductIds;
        editor.products = editor.products.filter(row => Number(row.productPk) !== id);
        delete editor.productValues[String(id)];
        if (Number(editor.representativeProductId) === id) {
          editor.representativeProductId = remainingProductIds[0] || null;
          editor.representativeProductRestricted = false;
          representativeProductTouched.value = true;
        }
        return;
      }
      editor.productIds = [...editor.productIds, id];
      if (!editor.products.some(row => Number(row.productPk) === id)) editor.products.push(clone(product));
      if (!editor.productValues[String(id)]) editor.productValues[String(id)] = {};
      if (!editor.representativeProductId && !editor.representativeProductRestricted) {
        editor.representativeProductId = id;
        representativeProductTouched.value = true;
      }
    }

    function representativeProductSelected(productPk) {
      return Number(editor.representativeProductId) === Number(productPk);
    }

    function selectRepresentativeProduct(product, event = null) {
      if (!editorEditable.value) return;
      const productPk = productPrimaryKey(product);
      if (!productPk || !editor.productIds.includes(productPk)) return;
      editor.representativeProductId = productPk;
      editor.representativeProductRestricted = false;
      representativeProductTouched.value = true;
      if (event?.currentTarget) event.currentTarget.checked = true;
    }

    function closeProductPicker() {
      productPickerOpen.value = false;
    }

    function addField() {
      if (!editorEditable.value) return;
      const field = emptyField();
      field.sortOrder = editor.fields.length;
      editor.fields.push(field);
      const draftKey = fieldDraftKey(field, editor.fields.length - 1);
      fieldOptionDrafts[draftKey] = "";
    }

    function removeField(index) {
      if (!editorEditable.value) return;
      const field = editor.fields[index];
      if (!field) return;
      if (commodityFieldIdentity(field) === optionRename.fieldKey) clearOptionRename();
      if (field.id) {
        field.enabled = false;
        return;
      }
      editor.fields.splice(index, 1);
      const draftKey = fieldDraftKey(field, index);
      delete fieldOptionDrafts[draftKey];
      delete fieldOptionInputRefs[draftKey];
    }

    function moveField(index, delta) {
      if (!editorEditable.value) return;
      const nextIndex = index + delta;
      if (nextIndex < 0 || nextIndex >= editor.fields.length) return;
      const [field] = editor.fields.splice(index, 1);
      editor.fields.splice(nextIndex, 0, field);
      editor.fields.forEach((item, itemIndex) => { item.sortOrder = itemIndex; });
    }

    function setOptionInputRef(draftKey, element) {
      if (element) fieldOptionInputRefs[draftKey] = element;
      else delete fieldOptionInputRefs[draftKey];
    }

    function focusOptionInput(draftKey) {
      nextTick(() => fieldOptionInputRefs[draftKey]?.focus());
    }

    function commodityFieldIdentity(field) {
      return text(field?.id) || text(field?.key);
    }

    function commodityOptionIdentity(option) {
      return text(option?.id) || text(option?.key);
    }

    function isOptionRenaming(field, option) {
      return Boolean(
        optionRename.fieldKey
        && optionRename.fieldKey === commodityFieldIdentity(field)
        && optionRename.optionKey === commodityOptionIdentity(option)
      );
    }

    function clearOptionRename() {
      optionRename.fieldKey = "";
      optionRename.optionKey = "";
      optionRename.draft = "";
      optionRename.originalLabel = "";
      optionRename.error = "";
    }

    function refocusOptionRename() {
      nextTick(() => optionRenameInput.value?.focus?.());
    }

    function commitOptionRename() {
      if (!optionRename.fieldKey) return true;
      const field = editor.fields.find(item => commodityFieldIdentity(item) === optionRename.fieldKey);
      const option = field?.options.find(item => commodityOptionIdentity(item) === optionRename.optionKey);
      if (!field || !option) {
        clearOptionRename();
        return true;
      }
      const label = text(optionRename.draft);
      if (!label) {
        optionRename.error = "选项名称不能为空";
        refocusOptionRename();
        return false;
      }
      if (label.length > 128) {
        optionRename.error = "选项名称不能超过128个字符";
        refocusOptionRename();
        return false;
      }
      const normalizedLabel = label.toLocaleLowerCase();
      const duplicated = field.options.some(item => (
        commodityOptionIdentity(item) !== optionRename.optionKey
        && text(item.label).toLocaleLowerCase() === normalizedLabel
      ));
      if (duplicated) {
        optionRename.error = `“${label}”已经存在`;
        refocusOptionRename();
        return false;
      }
      option.label = label;
      clearOptionRename();
      return true;
    }

    function cancelOptionRename() {
      clearOptionRename();
    }

    async function startOptionRename(field, option) {
      if (!canManage.value || saving.value) return;
      if (optionRename.fieldKey && !isOptionRenaming(field, option) && !commitOptionRename()) return;
      if (editorMode.value === "view") await startEditorEdit();
      if (!editorEditable.value) return;
      const fieldKey = commodityFieldIdentity(field);
      const optionKey = commodityOptionIdentity(option);
      const currentField = editor.fields.find(item => commodityFieldIdentity(item) === fieldKey);
      const currentOption = currentField?.options.find(item => commodityOptionIdentity(item) === optionKey);
      if (!currentField || !currentOption || currentField.enabled === false) return;
      optionRename.fieldKey = fieldKey;
      optionRename.optionKey = optionKey;
      optionRename.draft = text(currentOption.label);
      optionRename.originalLabel = text(currentOption.label);
      optionRename.error = "";
      await nextTick();
      optionRenameInput.value?.focus?.();
      optionRenameInput.value?.select?.();
    }

    function optionRenameInputSize() {
      return Math.max(6, Math.min(24, [...text(optionRename.draft)].length + 1));
    }

    function addOption(index) {
      if (!editorEditable.value) return;
      const field = editor.fields[index];
      if (!field) return;
      const draftKey = fieldDraftKey(field, index);
      const draft = text(fieldOptionDrafts[draftKey]);
      if (!draft) {
        focusOptionInput(draftKey);
        return;
      }
      const labels = draft.split(/[\\n,，、]/).map(text).filter(Boolean);
      const existing = new Set(field.options.map(option => text(option.label).toLocaleLowerCase()));
      labels.forEach(label => {
        if (existing.has(label.toLocaleLowerCase())) return;
        field.options.push({ ...emptyOption(), label, sortOrder: field.options.length });
        existing.add(label.toLocaleLowerCase());
      });
      fieldOptionDrafts[draftKey] = "";
      focusOptionInput(draftKey);
    }

    function removeOption(field, optionIndex) {
      if (!editorEditable.value) return;
      const option = field.options[optionIndex];
      if (!option) return;
      if (isOptionRenaming(field, option)) clearOptionRename();
      const optionKeys = new Set([text(option.key), text(option.id)].filter(Boolean));
      Object.values(editor.productValues).forEach(values => {
        if (!values || typeof values !== "object") return;
        const current = text(values[field.key]);
        if (optionKeys.has(current)) delete values[field.key];
        if (field.id && optionKeys.has(text(values[field.id]))) delete values[field.id];
      });
      field.options.splice(optionIndex, 1);
    }

    function optionIsSelected(productPk, field) {
      const value = editor.productValues[String(productPk)]?.[field.key];
      return Boolean(value);
    }

    function productValue(productPk, field) {
      return editor.productValues[String(productPk)]?.[field.key] || "";
    }

    function setProductValue(productPk, field, value) {
      const id = String(productPk);
      if (!editor.productValues[id]) editor.productValues[id] = {};
      editor.productValues[id][field.key] = text(value);
    }

    function optionLabel(field, key) {
      return field.options.find(option => text(option.key) === text(key))?.label || "";
    }

    function validateEditor() {
      if (!text(editor.shortName)) return "商品简称必填";
      if (!text(editor.name)) return "商品名称必填";
      if (partnerAttributesPendingRelease.value) return "合作设备的新选项待发布后可保存，当前仅预览";
      if (!editorAttributeOptions.value.includes(text(editor.commodityAttribute))) return "请选择商品属性";
      if (!editor.productIds.length) return "请至少选择一个下属产品";
      const seenFieldNames = new Set();
      for (const field of activeFields.value) {
        const name = text(field.name);
        if (!name) return "商品属性字段名称必填";
        const nameKey = name.toLocaleLowerCase();
        if (seenFieldNames.has(nameKey)) return `商品属性字段“${name}”重复`;
        seenFieldNames.add(nameKey);
        const enabledOptions = field.options.filter(option => option.enabled !== false && text(option.label));
        if (!enabledOptions.length) return `“${name}”至少需要一个可用选项`;
      }
      for (const productPk of editor.productIds) {
        const values = editor.productValues[String(productPk)] || {};
        for (const field of activeFields.value) {
          if (!text(values[field.key])) {
            const product = selectedProductRows.value.find(row => Number(row.productPk) === Number(productPk));
            return `请为“${product?.shortName || product?.name || productPk}”选择“${field.name}”`;
          }
        }
      }
      return "";
    }

    function buildPayload() {
      const payload = {
        name: text(editor.name),
        shortName: text(editor.shortName),
        status: text(editor.status) || "启用",
        commodityAttribute: text(editor.commodityAttribute),
        revision: editor.revision,
        fields: editor.fields.map((field, index) => ({
          id: field.id,
          key: field.key,
          name: text(field.name),
          fieldType: "single_select",
          required: true,
          enabled: field.enabled !== false,
          sortOrder: index,
          options: field.options.map((option, optionIndex) => ({
            id: option.id,
            key: option.key,
            label: text(option.label),
            enabled: true,
            sortOrder: optionIndex,
          })),
        })),
        productIds: editor.productIds.map(Number),
        productValues: Object.fromEntries(editor.productIds.map(productPk => [
          String(productPk),
          { ...(editor.productValues[String(productPk)] || {}) },
        ])),
        productAttributes: Object.fromEntries(
          selectedProductRows.value
            .filter(product => productPrimaryKey(product) > 0)
            .map(product => [String(productPrimaryKey(product)), productAttributeValue(product)]),
        ),
      };
      if (
        editorMode.value === "create"
        || representativeProductTouched.value
        || !editor.representativeProductRestricted
      ) {
        payload.representativeProductId = editor.representativeProductId || null;
      }
      return payload;
    }

    async function saveEditor() {
      if (!canManage.value || saving.value) return;
      if (!commitOptionRename()) return;
      const validationError = validateEditor();
      if (validationError) {
        openEditorError(validationError);
        return;
      }
      saving.value = true;
      const wasCreate = editorMode.value === "create";
      try {
        const payload = buildPayload();
        const response = wasCreate
          ? await apiPost(COMMODITIES_API, payload)
          : await apiPut(`${COMMODITIES_API}${editor.id}/`, payload);
        const saved = normalizeCommodity(response.item || payload);
        const index = rows.value.findIndex(row => row.id === saved.id);
        if (index >= 0) rows.value.splice(index, 1, saved);
        else rows.value.unshift(saved);
        if (saved.productDomain) selectedProductDomain.value = saved.productDomain;
        context.setCommodityDraftDirty?.(false);
        context.notify(wasCreate ? "商品已新增" : "商品已保存");
        if (wasCreate) {
          forceCloseEditor();
        } else {
          replaceEditor(saved);
          editorMode.value = "view";
          setEditorSnapshot();
        }
      } catch (caught) {
        openEditorError(formatError(caught));
      } finally {
        saving.value = false;
      }
    }

    async function openEditor(row = null, mode = "view") {
      const action = async () => {
        deletePendingId.value = 0;
        editorMode.value = mode;
        if (mode === "create") {
          replaceEditor(null);
        } else {
          try {
            const response = await apiGet(`${COMMODITIES_API}${row.id}/`);
            replaceEditor(response.item || row);
          } catch (caught) {
            openEditorError(formatError(caught), "加载失败");
            return;
          }
        }
        editorOpen.value = true;
        setEditorSnapshot();
        if (mode !== "view") await loadProducts();
        await nextTick();
        if (mode !== "view") editorNameInput.value?.focus?.();
      };
      if (editorDirty.value) context.requestNavigationWithDiscard(action);
      else await action();
    }

    async function startEditorEdit() {
      if (!canManage.value || editorMode.value !== "view") return;
      deletePendingId.value = 0;
      setEditorSnapshot();
      editorMode.value = "edit";
      await loadProducts();
      await nextTick();
      editorNameInput.value?.focus?.();
    }

    function cancelEditorEdit() {
      if (editorMode.value !== "edit") return;
      try {
        replaceEditor(JSON.parse(editorSnapshot.value || "{}"));
      } catch {
        replaceEditor(null);
      }
      editorMode.value = "view";
      setEditorSnapshot();
      context.setCommodityDraftDirty?.(false);
    }

    function requestDelete(row) {
      if (!canManage.value) return;
      deletePendingId.value = deletePendingId.value === row.id ? 0 : row.id;
    }

    async function deleteCommodity(row) {
      if (!row?.id || saving.value) return;
      saving.value = true;
      try {
        await apiDelete(`${COMMODITIES_API}${row.id}/`, { body: { revision: row.revision } });
        rows.value = rows.value.filter(item => item.id !== row.id);
        deletePendingId.value = 0;
        context.notify("商品已移入回收站");
        forceCloseEditor();
      } catch (caught) {
        openEditorError(formatError(caught), "删除失败");
      } finally {
        saving.value = false;
      }
    }

    function formatUpdatedAt(value) {
      if (!value) return "-";
      return text(value).replace("T", " ").slice(0, 16);
    }

    watch(editorDirty, value => context.setCommodityDraftDirty?.(value), { immediate: true });
    watch(keyword, () => {
      tablePage.value = 1;
      window.clearTimeout(loadCommodities.timer);
      loadCommodities.timer = window.setTimeout(loadCommodities, 220);
    });
    watch(selectedProductDomain, () => { tablePage.value = 1; });
    watch(tablePageCount, count => { tablePage.value = Math.min(tablePage.value, count); });
    watch(tablePage, async () => {
      await nextTick();
      if (tableScrollRef.value) tableScrollRef.value.scrollTop = 0;
    });
    watch(commodityProductDomainOptions, options => {
      if (!selectedProductDomain.value || !options.includes(selectedProductDomain.value)) {
        selectedProductDomain.value = options[0] || "";
      }
    }, { immediate: true });
    watch(() => context.activeModule.value, moduleId => {
      if (moduleId === "commodities" && !rows.value.length) loadCommodities();
    });
    onMounted(() => {
      context.setCommodityDraftDiscardHandler?.(forceCloseEditor);
      loadCommodities();
    });
    onBeforeUnmount(() => {
      if (tableDrag.pointerId !== null) stopTableDrag({ pointerId: tableDrag.pointerId });
      window.clearTimeout(loadCommodities.timer);
      context.setCommodityDraftDirty?.(false);
      context.setCommodityDraftDiscardHandler?.(null);
    });

    return {
      ...context,
      rows,
      visibleRows,
      pagedRows,
      tablePage,
      tablePageCount,
      tableScrollRef,
      COMMODITIES_PAGE_SIZE,
      startTableDrag,
      scrollTableByKeyboard,
      suppressDraggedTableClick,
      products,
      keyword,
      selectedProductDomain,
      commodityProductDomainOptions,
      commodityImageSrc,
      handleCommodityImageError,
      loading,
      productsLoading,
      saving,
      error,
      canView,
      canManage,
      editorEditable,
      editorOpen,
      editorMode,
      editor,
      saveErrorDialog,
      productPickerOpen,
      productPickerKeyword,
      productPickerInput,
      editorNameInput,
      productPickerSelectedOnly,
      deletePendingId,
      editorDirty,
      activeFields,
      selectedProductRows,
      editorCoverProduct,
      pickerRows,
      selectedProductCount,
      editorAttributeOptions,
      partnerAttributesPendingRelease,
      PRODUCT_ATTRIBUTE_OPTIONS,
      commodityAttributeBadgeStyle,
      commodityAttributeChoiceStyle,
      commodityProductLabel,
      resolvedCommodityAttributeColor,
      productAttributeColumnVisible,
      productAttributeFieldVisible,
      productAttributeFieldEditable,
      productAttributeValue,
      setProductAttribute,
      fieldOptionDrafts,
      optionRename,
      optionRenameInput,
      fieldDraftKey,
      setOptionInputRef,
      productBoundToOtherCommodity,
      openEditor,
      startEditorEdit,
      cancelEditorEdit,
      requestCloseEditor,
      closeEditorError,
      toggleEditorStatus,
      loadCommodities,
      saveEditor,
      openProductPicker,
      closeProductPicker,
      productSelected,
      toggleProduct,
      representativeProductSelected,
      selectRepresentativeProduct,
      addField,
      removeField,
      moveField,
      addOption,
      removeOption,
      isOptionRenaming,
      startOptionRename,
      commitOptionRename,
      cancelOptionRename,
      optionRenameInputSize,
      optionIsSelected,
      productValue,
      setProductValue,
      optionLabel,
      requestDelete,
      deleteCommodity,
      formatUpdatedAt,
      clone,
      text,
      ArrowDown,
      ArrowUp,
      Check,
      Edit3,
      Loader2,
      Package,
      Plus,
      RefreshCw,
      Search,
      Trash2,
      X,
    };
  },
};
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col overflow-hidden bg-slate-50">
    <header class="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3">
      <nav v-if="!domainMaterialsScoped" class="flex min-w-0 flex-1 items-center gap-1.5 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden" aria-label="商品产品域">
        <button
          v-for="option in commodityProductDomainOptions"
          :key="option"
          type="button"
          class="inline-flex h-8 shrink-0 items-center rounded-md border px-3 text-xs font-semibold transition-colors"
          :class="selectedProductDomain === option ? 'border-blue-600 bg-blue-600 text-white shadow-sm' : 'border-slate-200 bg-white text-slate-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700'"
          :aria-pressed="selectedProductDomain === option"
          @click="selectedProductDomain = option"
        >
          {{ option }}
        </button>
      </nav>
      <div class="ml-auto flex min-w-0 flex-1 items-center justify-end gap-2 sm:max-w-[680px]">
        <label class="flex h-9 min-w-0 flex-1 items-center gap-2 rounded-md border border-slate-200 bg-white px-3 focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-100">
          <Search class="h-4 w-4 shrink-0 text-slate-400" />
          <input v-model.trim="keyword" class="min-w-0 flex-1 border-0 bg-transparent text-sm outline-none placeholder:text-slate-400" placeholder="搜索商品简称或名称" />
          <button v-if="keyword" type="button" class="text-slate-400 hover:text-slate-700" aria-label="清除搜索" @click="keyword = ''"><X class="h-4 w-4" /></button>
        </label>
        <button type="button" class="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-slate-200 bg-white text-slate-500 transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700 disabled:opacity-50" title="刷新" :disabled="loading" @click="loadCommodities"><RefreshCw class="h-4 w-4" :class="loading ? 'animate-spin' : ''" /></button>
        <button v-if="canManage" type="button" class="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white transition-colors hover:bg-blue-700" @click="openEditor(null, 'create')"><Plus class="h-4 w-4" />新增商品</button>
      </div>
    </header>

    <div v-if="error" class="mx-4 mt-3 flex shrink-0 items-center justify-between gap-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
      <span class="truncate">{{ error }}</span>
      <button type="button" class="shrink-0 font-semibold underline" @click="loadCommodities">重试</button>
    </div>

    <div class="min-h-0 min-w-0 flex-1 p-3">
      <section class="flex h-full min-h-0 min-w-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        <div
          ref="tableScrollRef"
          class="min-h-0 min-w-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing"
          role="region"
          aria-label="商品列表，可拖拽或使用左右方向键横向浏览"
          tabindex="0"
          @pointerdown="startTableDrag"
          @keydown="scrollTableByKeyboard"
          @click.capture="suppressDraggedTableClick"
        >
        <table class="w-full table-fixed border-separate border-spacing-0 select-none text-sm" :class="domainMaterialsScoped ? 'min-w-[1788px]' : 'min-w-[1938px]'" @dragstart.prevent>
          <caption class="sr-only">商品列表</caption>
          <colgroup><col class="w-[52px]" /><col class="w-[76px]" /><col class="w-[300px]" /><col v-if="!domainMaterialsScoped" class="w-[150px]" /><col class="w-[150px]" /><col class="w-[150px]" /><col class="w-[150px]" /><col class="w-[120px]" /><col class="w-[320px]" /><col class="w-[90px]" /><col class="w-[230px]" /><col class="w-[150px]" /></colgroup>
          <thead class="sticky top-0 z-30 bg-white">
            <tr class="bg-gray-50 text-center text-xs font-semibold text-slate-500">
              <th class="sticky left-0 z-40 border-b border-r border-gray-100 bg-gray-50 px-1 py-2 text-center">序号</th>
              <th class="sticky left-[52px] z-40 border-b border-r border-gray-100 bg-gray-50 px-2 py-2 text-center">商品图片</th>
              <th class="sticky left-[128px] z-40 border-b border-r border-slate-200 bg-gray-50 px-3 py-2 text-left shadow-[4px_0_12px_-4px_rgba(0,0,0,0.08)]">商品</th>
              <th v-if="!domainMaterialsScoped" class="border-b border-r border-gray-100 bg-gray-50 px-3 py-2 text-center">产品域</th>
              <th class="border-b border-r border-gray-100 bg-gray-50 px-3 py-2 text-center">一级分类</th>
              <th class="border-b border-r border-gray-100 bg-gray-50 px-3 py-2 text-center">二级分类</th>
              <th class="border-b border-r border-gray-100 bg-gray-50 px-3 py-2 text-center">三级分类</th>
              <th class="border-b border-r border-gray-100 bg-gray-50 px-3 py-2 text-center">商品属性</th>
              <th class="border-b border-r border-gray-100 bg-gray-50 px-3 py-2 text-left">具体产品</th>
              <th class="border-b border-r border-gray-100 bg-gray-50 px-3 py-2 text-center">产品数</th>
              <th class="border-b border-r border-gray-100 bg-gray-50 px-3 py-2 text-left">分类属性</th>
              <th class="border-b border-gray-100 bg-gray-50 px-3 py-2 text-center">更新时间</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="(row, index) in pagedRows"
              :key="row.id"
              tabindex="0"
              role="button"
              class="group cursor-pointer text-slate-600 hover:bg-blue-50/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-blue-500"
              :class="index % 2 ? 'bg-slate-50' : 'bg-white'"
              :aria-label="`查看商品：${row.shortName || row.name || row.id}`"
              @click="openEditor(row, 'view')"
              @keydown.enter.prevent="openEditor(row, 'view')"
              @keydown.space.prevent="openEditor(row, 'view')"
            >
              <td class="sticky left-0 z-10 border-b border-r border-gray-100 px-1 py-1.5 text-center text-[11px] font-semibold text-slate-400 group-hover:bg-blue-50" :class="index % 2 ? 'bg-slate-50' : 'bg-white'">{{ (tablePage - 1) * COMMODITIES_PAGE_SIZE + index + 1 }}</td>
              <td class="sticky left-[52px] z-10 border-b border-r border-gray-100 px-2 py-1.5 text-center group-hover:bg-blue-50" :class="index % 2 ? 'bg-slate-50' : 'bg-white'">
                <span class="mx-auto flex h-10 w-10 items-center justify-center overflow-hidden rounded-md border border-slate-200 bg-slate-50 text-blue-600">
                  <img v-if="commodityImageSrc(row)" :src="commodityImageSrc(row)" alt="" draggable="false" loading="lazy" decoding="async" class="h-full w-full object-cover" @error="handleCommodityImageError(row)" />
                  <Package v-else class="h-5 w-5" />
                </span>
              </td>
              <td class="sticky left-[128px] z-10 border-b border-r border-slate-200 px-3 py-1.5 text-left shadow-[4px_0_12px_-4px_rgba(0,0,0,0.08)] group-hover:bg-blue-50" :class="index % 2 ? 'bg-slate-50' : 'bg-white'">
                <div class="truncate text-[13px] font-semibold leading-5 text-blue-700" :title="row.shortName">{{ row.shortName || '-' }}</div>
                <div class="mt-0.5 truncate text-[11px] font-normal leading-4 text-slate-400" :title="row.name">{{ row.name || '-' }}</div>
              </td>
              <td v-if="!domainMaterialsScoped" class="border-b border-r border-gray-100 px-3 py-2 text-center"><div class="truncate text-xs text-slate-600" :title="row.productDomain">{{ row.productDomain || '-' }}</div></td>
              <td class="border-b border-r border-gray-100 px-3 py-2 text-center"><div class="truncate text-xs text-slate-600" :title="row.levelTwo">{{ row.levelTwo || '-' }}</div></td>
              <td class="border-b border-r border-gray-100 px-3 py-2 text-center"><div class="truncate text-xs text-slate-600" :title="row.category">{{ row.category || '-' }}</div></td>
              <td class="border-b border-r border-gray-100 px-3 py-2 text-center"><div class="truncate text-xs text-slate-600" :title="row.levelFour">{{ row.levelFour || '-' }}</div></td>
              <td class="border-b border-r border-gray-100 px-3 py-2 text-center"><span class="inline-flex items-center gap-1.5 whitespace-nowrap rounded border px-2 py-1 text-xs font-semibold" :style="commodityAttributeBadgeStyle(row.commodityAttribute, row.commodityAttributeTextColor, row.commodityAttributeBackgroundColor)"><span class="h-1.5 w-1.5 shrink-0 rounded-full" :style="{ backgroundColor: row.commodityAttributeTextColor }" aria-hidden="true"></span>{{ row.commodityAttribute }}</span></td>
              <td class="border-b border-r border-gray-100 px-3 py-2 text-left">
                <div class="flex flex-wrap gap-1">
                  <span v-for="product in row.products" :key="product.productPk" class="min-w-0 max-w-full break-all whitespace-normal rounded border border-blue-100 bg-blue-50 px-2 py-1 text-[11px] font-medium leading-4 text-slate-700" :title="commodityProductLabel(product)">{{ commodityProductLabel(product) }}</span>
                  <span v-if="!row.products.length" class="text-xs text-slate-400">暂无</span>
                </div>
              </td>
              <td class="border-b border-r border-gray-100 px-3 py-2 text-center"><span class="inline-flex min-w-8 items-center justify-center rounded-md bg-blue-50 px-2 py-1 text-xs font-bold text-blue-700">{{ row.productIds.length }}</span></td>
              <td class="border-b border-r border-gray-100 px-3 py-2"><div class="flex max-h-12 flex-wrap gap-1 overflow-hidden"><span v-for="field in row.fields.filter(item => item.enabled !== false)" :key="field.id || field.key" class="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[11px] font-semibold text-slate-600">{{ field.name }}</span><span v-if="!row.fields.filter(item => item.enabled !== false).length" class="text-xs text-slate-400">暂无</span></div></td>
              <td class="border-b border-gray-100 px-3 py-2 text-center text-xs text-slate-500">{{ formatUpdatedAt(row.updatedAt) }}</td>
            </tr>
            <tr v-if="!visibleRows.length"><td :colspan="domainMaterialsScoped ? 11 : 12" class="h-64 border-b border-gray-100 px-4 text-center text-sm text-slate-400">{{ loading ? '正在加载商品...' : (keyword ? '暂无匹配商品' : '当前产品域暂无商品') }}</td></tr>
          </tbody>
        </table>
        </div>
        <footer class="relative flex shrink-0 items-center justify-center border-t border-gray-100 bg-white px-3 py-2">
          <span class="absolute left-3 hidden text-xs text-slate-500 sm:block">共 {{ visibleRows.length }} 条 · 每页 {{ COMMODITIES_PAGE_SIZE }} 条</span>
          <nav class="flex items-center gap-1 rounded-md border border-slate-100 bg-slate-50 p-0.5" aria-label="商品列表分页">
            <button type="button" class="rounded px-2.5 py-1 text-xs text-slate-600 hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="tablePage <= 1" @click="tablePage--">上一页</button>
            <span class="min-w-14 text-center text-xs font-medium text-slate-600">{{ tablePage }} / {{ tablePageCount }}</span>
            <button type="button" class="rounded px-2.5 py-1 text-xs text-slate-600 hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="tablePage >= tablePageCount" @click="tablePage++">下一页</button>
          </nav>
        </footer>
      </section>
    </div>

    <Teleport to="body">
      <div v-if="editorOpen" v-floating-layer="floatingLayerBinding('commodity-editor')" class="fixed inset-0 flex items-center justify-center bg-slate-950/40 p-3" v-backdrop-dismiss="requestCloseEditor">
        <section class="flex h-[calc(100vh-24px)] w-[min(1600px,calc(100vw-24px))] min-w-0 flex-col overflow-hidden rounded-lg bg-white shadow-2xl" role="dialog" aria-modal="true" aria-labelledby="commodity-editor-title" @click.stop @keydown.esc.stop.prevent="requestCloseEditor">
          <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
            <div class="min-w-0"><h3 id="commodity-editor-title" class="truncate text-base font-bold text-slate-900">{{ editorMode === 'create' ? '新增商品' : (editorMode === 'view' ? '商品详情' : '编辑商品') }}</h3><p class="mt-1 text-xs text-slate-400">一个商品可绑定多个产品，一个产品只能归属一个商品</p></div>
            <button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700" title="关闭" @click="requestCloseEditor"><X class="h-5 w-5" /></button>
          </header>
          <div class="min-h-0 flex-1 overflow-auto bg-slate-50 p-4 lg:overflow-hidden">
            <div class="grid min-h-full gap-4 lg:h-full lg:min-h-0 lg:grid-cols-[minmax(340px,0.72fr)_minmax(620px,1.28fr)]">
              <section class="min-h-0 rounded-lg border border-slate-200 bg-white p-4 shadow-sm lg:overflow-y-auto">
                <div class="mb-4">
                  <div class="mb-1 text-xs font-bold text-slate-500">封面图片</div>
                  <div class="flex h-24 w-40 items-center justify-center overflow-hidden rounded-md border border-slate-200 bg-slate-50">
                    <img
                      v-if="commodityImageSrc(editorCoverProduct)"
                      :src="commodityImageSrc(editorCoverProduct)"
                      alt="商品封面图片"
                      decoding="async"
                      class="h-full w-full object-contain"
                      @error="handleCommodityImageError(editorCoverProduct)"
                    />
                    <div v-else class="flex flex-col items-center gap-1 text-slate-400"><Package class="h-6 w-6" /><span class="text-[11px]">暂无封面</span></div>
                  </div>
                </div>
                <p v-if="partnerAttributesPendingRelease" class="text-sm text-slate-500" role="status">合作设备的新选项待发布后可保存，当前仅预览。</p>
                <div class="grid gap-3">
                  <div class="flex items-end gap-3">
                    <label class="field-label min-w-0 flex-1"><span>商品简称 <b>*</b></span><input ref="editorNameInput" v-model.trim="editor.shortName" :readonly="!editorEditable" placeholder="请输入商品简称" /></label>
                    <button type="button" class="mb-0 inline-flex h-10 shrink-0 items-center justify-center rounded-md border px-3 text-xs font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-70" :class="editor.status === '启用' ? 'border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100' : 'border-red-200 bg-red-50 text-red-700 hover:bg-red-100'" :disabled="!editorEditable" :aria-pressed="editor.status === '启用'" :title="editorEditable ? '点击切换状态' : '商品状态'" @click="toggleEditorStatus">{{ editor.status || '启用' }}</button>
                  </div>
                  <label class="field-label"><span>商品名称 <b>*</b></span><input v-model.trim="editor.name" :readonly="!editorEditable" placeholder="请输入商品名称" /></label>
                  <fieldset class="min-w-0" :disabled="!editorEditable">
                    <legend class="mb-1 text-xs font-bold text-slate-500">商品属性 <b class="text-red-500">*</b></legend>
                    <div class="grid grid-cols-2 gap-2" :class="editorAttributeOptions.length === 4 ? 'sm:grid-cols-4' : 'sm:grid-cols-5'">
                      <label
                        v-for="option in editorAttributeOptions"
                        :key="option"
                        class="flex h-9 items-center justify-center gap-1 whitespace-nowrap rounded-md border px-1.5 text-xs font-semibold transition-[filter,box-shadow]"
                        :class="editorEditable ? 'cursor-pointer hover:brightness-[0.98]' : 'cursor-default opacity-75'"
                        :style="commodityAttributeChoiceStyle(option, editor.commodityAttribute === option)"
                      >
                        <input v-model="editor.commodityAttribute" type="radio" name="commodity-attribute" :value="option" class="h-3.5 w-3.5 shrink-0" :style="{ accentColor: resolvedCommodityAttributeColor(option) }" />
                        <span>{{ option }}</span>
                      </label>
                    </div>
                  </fieldset>
                </div>
                <div class="mt-6 flex items-center justify-between gap-2 border-b border-slate-100 pb-2"><h4 class="text-sm font-bold text-slate-900">商品属性字段</h4><button v-if="editorEditable" type="button" class="inline-flex h-8 items-center gap-1 rounded-md bg-blue-600 px-2.5 text-xs font-semibold text-white hover:bg-blue-700" @click="addField"><Plus class="h-3.5 w-3.5" />新增字段</button></div>
                <div class="mt-3 space-y-3">
                  <div v-for="(field, fieldIndex) in editor.fields" :key="field.id || field.key" class="group rounded-md border p-3" :class="field.enabled === false ? 'border-slate-200 bg-slate-50 opacity-65' : 'border-slate-200 bg-white'">
                    <div class="flex items-start gap-2">
                      <div class="min-w-0 flex-1"><input v-model.trim="field.name" class="h-8 w-full rounded-md border border-slate-200 px-2 text-sm font-semibold outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-100" :disabled="!editorEditable || field.enabled === false" placeholder="字段名称，例如：长度" /><div v-if="field.enabled === false" class="mt-2 text-xs text-slate-400">已停用</div></div>
                      <div class="flex shrink-0 items-center gap-0.5 pt-0.5" data-field-actions>
                        <button type="button" class="inline-flex h-7 w-7 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700 disabled:opacity-30" :disabled="!editorEditable || fieldIndex === 0" title="上移" @click="moveField(fieldIndex, -1)"><ArrowUp class="h-3.5 w-3.5" /></button>
                        <button type="button" class="inline-flex h-7 w-7 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700 disabled:opacity-30" :disabled="!editorEditable || fieldIndex === editor.fields.length - 1" title="下移" @click="moveField(fieldIndex, 1)"><ArrowDown class="h-3.5 w-3.5" /></button>
                        <button type="button" class="inline-flex h-7 w-7 items-center justify-center rounded-md text-red-400 hover:bg-red-50 hover:text-red-600 disabled:opacity-30" :title="field.id ? '停用字段' : '删除字段'" :disabled="!editorEditable" @click="removeField(fieldIndex)"><Trash2 class="h-3.5 w-3.5" /></button>
                      </div>
                    </div>
                    <div v-if="field.enabled !== false" class="mt-3">
                      <div class="flex flex-wrap items-center gap-1.5">
                        <span
                          v-for="(option, optionIndex) in field.options"
                          :key="option.id || option.key"
                          class="inline-flex h-8 max-w-full items-center gap-1.5 rounded-md border px-2.5 text-xs font-semibold"
                          :class="[
                            option.enabled === false ? 'border-slate-200 bg-slate-100 text-slate-400 line-through' : 'border-blue-100 bg-blue-50 text-blue-700',
                            isOptionRenaming(field, option) ? 'ring-2 ring-blue-200' : '',
                          ]"
                        >
                          <input
                            v-if="isOptionRenaming(field, option)"
                            ref="optionRenameInput"
                            v-model="optionRename.draft"
                            type="text"
                            maxlength="128"
                            :size="optionRenameInputSize()"
                            class="h-6 min-w-[64px] max-w-[220px] rounded-md border bg-white px-1.5 text-xs font-semibold text-slate-800 outline-none"
                            :class="optionRename.error ? 'border-red-400 ring-2 ring-red-100' : 'border-blue-300 focus:ring-2 focus:ring-blue-100'"
                            :aria-invalid="Boolean(optionRename.error)"
                            :aria-describedby="optionRename.error ? `option-rename-error-${fieldIndex}` : undefined"
                            aria-label="重命名商品属性选项"
                            @click.stop
                            @dblclick.stop
                            @keydown.enter.prevent.stop="commitOptionRename"
                            @keydown.esc.prevent.stop="cancelOptionRename"
                            @blur="commitOptionRename"
                          />
                          <button
                            v-else-if="canManage"
                            type="button"
                            class="min-w-0 truncate text-left outline-none focus-visible:rounded-sm focus-visible:ring-2 focus-visible:ring-blue-400"
                            :title="`单击重命名：${option.label}`"
                            :aria-label="`重命名选项：${option.label}`"
                            @click.stop="startOptionRename(field, option)"
                            @keydown.enter.prevent.stop="startOptionRename(field, option)"
                            @keydown.f2.prevent.stop="startOptionRename(field, option)"
                          >{{ option.label }}</button>
                          <span v-else class="truncate">{{ option.label }}</span>
                          <button v-if="!isOptionRenaming(field, option)" type="button" class="inline-flex h-5 w-5 items-center justify-center rounded-full hover:bg-white/70" :disabled="!editorEditable" title="移除选项" @click.stop="removeOption(field, optionIndex)"><X class="h-3 w-3" /></button>
                        </span>
                        <span v-if="!field.options.length" class="text-xs text-slate-400">暂无选项</span>
                      </div>
                      <p v-if="optionRename.error && optionRename.fieldKey === (text(field.id) || text(field.key))" :id="`option-rename-error-${fieldIndex}`" class="mt-1.5 text-xs font-medium text-red-600">{{ optionRename.error }}</p>
                      <div class="pointer-events-none ml-auto mt-2 flex h-8 w-1/2 min-w-[180px] items-center gap-2 opacity-0 transition-opacity group-hover:pointer-events-auto group-hover:opacity-100 group-focus-within:pointer-events-auto group-focus-within:opacity-100" :class="text(fieldOptionDrafts[fieldDraftKey(field, fieldIndex)]) ? 'pointer-events-auto opacity-100' : ''"><input v-model="fieldOptionDrafts[fieldDraftKey(field, fieldIndex)]" :ref="element => setOptionInputRef(fieldDraftKey(field, fieldIndex), element)" class="h-8 min-w-0 flex-1 rounded-md border border-blue-300 px-2 text-xs outline-none focus:ring-2 focus:ring-blue-100 disabled:bg-slate-100" :disabled="!editorEditable" placeholder="输入选项" @keydown.enter.prevent="addOption(fieldIndex)" /><button type="button" class="inline-flex h-8 shrink-0 items-center gap-1 rounded-md border border-blue-200 bg-blue-50 px-2.5 text-xs font-semibold text-blue-700 hover:bg-blue-100 disabled:opacity-50" :disabled="!editorEditable" @click="addOption(fieldIndex)"><Plus class="h-3.5 w-3.5" />新增</button></div>
                    </div>
                  </div>
                  <div v-if="!editor.fields.length" class="rounded-md border border-dashed border-slate-200 py-8 text-center text-sm text-slate-400">暂无商品属性字段</div>
                </div>
              </section>

              <section class="flex min-h-[360px] flex-col rounded-lg border border-slate-200 bg-white p-4 shadow-sm lg:min-h-0">
                <div class="mb-4 flex flex-wrap items-center justify-between gap-2"><div><h4 class="text-sm font-bold text-slate-900">下属产品</h4><p class="mt-1 text-xs text-slate-400">已选择 {{ selectedProductCount }} 个产品</p></div><button v-if="editorEditable" type="button" class="inline-flex h-8 items-center gap-1 rounded-md bg-blue-600 px-2.5 text-xs font-semibold text-white hover:bg-blue-700" @click="openProductPicker"><Plus class="h-3.5 w-3.5" />选择产品</button></div>
                <div class="min-h-0 flex-1 overflow-auto rounded-md border border-slate-200">
                  <table class="w-full min-w-[760px] table-fixed border-collapse text-xs"><colgroup><col class="w-[84px]" /><col class="w-[220px]" /><col v-if="productAttributeColumnVisible" class="w-[140px]" /><col v-for="field in activeFields" :key="field.id || field.key" class="w-[150px]" /></colgroup><thead class="sticky top-0 z-10 bg-slate-50"><tr class="text-slate-500"><th class="border-b border-r border-slate-200 px-2 py-2 text-center font-semibold">代表产品</th><th class="border-b border-r border-slate-200 px-3 py-2 text-left font-semibold">产品</th><th v-if="productAttributeColumnVisible" class="border-b border-r border-slate-200 px-2 py-2 text-center font-semibold">产品属性</th><th v-for="field in activeFields" :key="field.id || field.key" class="border-b border-r border-slate-200 px-2 py-2 text-center font-semibold">{{ field.name }}<span class="text-red-500">*</span></th></tr></thead><tbody><tr v-for="(product, index) in selectedProductRows" :key="product.productPk" class="border-b border-slate-100" :class="index % 2 ? 'bg-slate-50/35' : 'bg-white'"><td class="border-r border-slate-100 px-2 py-2 text-center"><input type="checkbox" class="h-4 w-4 rounded border-slate-300 accent-blue-600 disabled:cursor-default" :checked="representativeProductSelected(product.productPk)" :disabled="!editorEditable" :aria-label="`设为代表产品：${product.shortName || product.name || product.productPk}`" @change="selectRepresentativeProduct(product, $event)" /></td><td class="border-r border-slate-100 px-3 py-2"><div class="break-words font-semibold leading-5 text-slate-800" :title="product.name">{{ product.shortName || product.name || '-' }}</div><div class="break-words text-[11px] leading-4 text-slate-400" :title="product.model">{{ product.model || product.kingdeeCode || '-' }}</div></td><td v-if="productAttributeColumnVisible" class="border-r border-slate-100 px-2 py-2 text-center" data-product-attribute><select v-if="productAttributeFieldEditable(product)" :value="productAttributeValue(product)" class="h-8 w-full min-w-0 rounded-md border border-slate-200 bg-white px-2 text-xs font-semibold text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" aria-label="产品属性" @change="setProductAttribute(product, $event.target.value)"><option v-for="option in PRODUCT_ATTRIBUTE_OPTIONS" :key="option" :value="option">{{ option }}</option></select><span v-else-if="productAttributeFieldVisible(product)" class="inline-flex max-w-full rounded border border-slate-200 bg-slate-50 px-2 py-1 text-xs font-semibold text-slate-600" :title="productAttributeValue(product)">{{ productAttributeValue(product) }}</span><span v-else class="text-slate-300">-</span></td><td v-for="field in activeFields" :key="`${product.productPk}-${field.key}`" class="border-r border-slate-100 px-2 py-2"><select :value="productValue(product.productPk, field)" class="h-8 w-full min-w-0 rounded-md border px-2 text-xs outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-100" :class="!optionIsSelected(product.productPk, field) ? 'border-amber-300 bg-amber-50/40' : 'border-slate-200'" :disabled="!editorEditable" @change="setProductValue(product.productPk, field, $event.target.value)"><option value="">请选择</option><option v-for="option in field.options.filter(item => item.enabled !== false || item.key === productValue(product.productPk, field))" :key="option.id || option.key" :value="option.key">{{ option.label }}</option></select></td></tr><tr v-if="!selectedProductRows.length"><td :colspan="Math.max(2, activeFields.length + 2 + (productAttributeColumnVisible ? 1 : 0))" class="px-3 py-14 text-center text-sm text-slate-400">暂无绑定产品</td></tr></tbody></table>
                </div>
              </section>
            </div>
          </div>
          <footer class="flex shrink-0 items-center justify-center gap-2 border-t border-slate-200 bg-white px-5 py-3">
            <template v-if="editorMode === 'view'">
              <template v-if="canManage && deletePendingId === editor.id">
                <button type="button" class="inline-flex h-9 min-w-[88px] items-center justify-center rounded-md bg-red-600 px-4 text-xs font-semibold text-white hover:bg-red-700 disabled:cursor-wait disabled:bg-slate-300" :disabled="saving" @click="deleteCommodity(editor)"><Loader2 v-if="saving" class="mr-1.5 h-4 w-4 animate-spin" />{{ saving ? '删除中' : '确认删除' }}</button>
                <button type="button" class="inline-flex h-9 min-w-[88px] items-center justify-center rounded-md border border-slate-200 bg-white px-4 text-xs font-semibold text-slate-600 hover:bg-slate-50" :disabled="saving" @click="deletePendingId = 0">取消</button>
              </template>
              <template v-else-if="canManage">
                <button type="button" class="inline-flex h-9 min-w-[88px] items-center justify-center gap-1.5 rounded-md border border-red-200 bg-white px-4 text-xs font-semibold text-red-600 hover:bg-red-50" @click="requestDelete(editor)"><Trash2 class="h-4 w-4" />删除</button>
                <button type="button" class="inline-flex h-9 min-w-[88px] items-center justify-center gap-1.5 rounded-md bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-700" @click="startEditorEdit"><Edit3 class="h-4 w-4" />编辑</button>
              </template>
              <button v-else type="button" class="inline-flex h-9 min-w-[88px] items-center justify-center rounded-md border border-slate-200 bg-white px-4 text-xs font-semibold text-slate-600 hover:bg-slate-50" @click="requestCloseEditor">关闭</button>
            </template>
            <template v-else>
              <button type="button" class="inline-flex h-9 min-w-[88px] items-center justify-center rounded-md border border-slate-200 bg-white px-4 text-xs font-semibold text-slate-600 hover:bg-slate-50" :disabled="saving" @click="editorMode === 'edit' ? cancelEditorEdit() : requestCloseEditor()">取消</button>
              <button type="button" class="inline-flex h-9 min-w-[88px] items-center justify-center gap-1.5 rounded-md bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-wait disabled:bg-slate-300" :disabled="saving || partnerAttributesPendingRelease" @click="saveEditor"><Loader2 v-if="saving" class="h-4 w-4 animate-spin" /><span>{{ saving ? '保存中' : '保存' }}</span></button>
            </template>
          </footer>
        </section>
      </div>

      <div v-if="productPickerOpen" v-floating-layer="floatingLayerBinding('commodity-product-picker')" class="fixed inset-0 flex items-center justify-center bg-slate-950/45 p-4" v-backdrop-dismiss="closeProductPicker">
        <section class="flex h-[min(720px,calc(100vh-48px))] w-[min(920px,calc(100vw-32px))] flex-col overflow-hidden rounded-lg bg-white shadow-2xl" role="dialog" aria-modal="true" @click.stop @keydown.esc.stop.prevent="closeProductPicker">
          <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-200 px-5 py-4"><div><h3 class="text-base font-bold text-slate-900">选择下属产品</h3><p class="mt-1 text-xs text-slate-400">一个产品只能绑定一个商品</p></div><button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700" @click="closeProductPicker"><X class="h-5 w-5" /></button></header>
          <div class="flex shrink-0 items-center gap-2 border-b border-slate-100 px-5 py-3"><label class="flex h-9 min-w-0 flex-1 items-center gap-2 rounded-md border border-slate-200 px-3 focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-100"><Search class="h-4 w-4 shrink-0 text-slate-400" /><input ref="productPickerInput" v-model.trim="productPickerKeyword" class="min-w-0 flex-1 border-0 bg-transparent text-sm outline-none" placeholder="搜索产品名称、简称、型号或金蝶代码" /></label><button type="button" class="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-md border px-3 text-xs font-semibold transition-colors" :class="productPickerSelectedOnly ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'" @click="productPickerSelectedOnly = !productPickerSelectedOnly"><Check class="h-3.5 w-3.5" />已选</button></div>
          <div v-if="productsLoading" class="flex min-h-0 flex-1 items-center justify-center text-sm text-slate-400"><Loader2 class="mr-2 h-4 w-4 animate-spin" />正在加载产品</div>
          <div v-else class="min-h-0 flex-1 overflow-auto p-4"><div class="overflow-hidden rounded-md border border-slate-200"><table class="w-full min-w-[680px] table-fixed border-collapse text-sm"><colgroup><col class="w-[56px]" /><col class="w-[260px]" /><col class="w-[180px]" /><col /></colgroup><thead class="bg-slate-50 text-xs font-semibold text-slate-500"><tr><th class="border-b border-r border-slate-200 px-3 py-2 text-center">选择</th><th class="border-b border-r border-slate-200 px-3 py-2 text-left">产品</th><th class="border-b border-r border-slate-200 px-3 py-2 text-left">规格型号</th><th class="border-b border-slate-200 px-3 py-2 text-left">分类</th></tr></thead><tbody><tr v-for="(product, index) in pickerRows" :key="product.productPk" class="cursor-pointer border-b border-slate-100 transition-colors hover:bg-blue-50/50" :class="[index % 2 ? 'bg-slate-50/35' : 'bg-white', productSelected(product.productPk) ? 'bg-blue-50/70' : '', productBoundToOtherCommodity(product) ? 'cursor-not-allowed opacity-55' : '']" @click="toggleProduct(product)"><td class="border-r border-slate-100 px-3 py-2 text-center"><span class="inline-flex h-5 w-5 items-center justify-center rounded border" :class="productSelected(product.productPk) ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-300 bg-white'"><Check v-if="productSelected(product.productPk)" class="h-3.5 w-3.5" /></span></td><td class="border-r border-slate-100 px-3 py-2"><div class="truncate font-semibold text-slate-800">{{ product.shortName || product.name || '-' }}</div><div class="truncate text-[11px] text-slate-400">{{ productBoundToOtherCommodity(product) ? `已归属${product.commodity?.shortName || product.commodity?.name || '其他商品'}` : (product.kingdeeCode || product.id || '-') }}</div></td><td class="border-r border-slate-100 px-3 py-2 text-slate-600">{{ product.model || '-' }}</td><td class="truncate px-3 py-2 text-xs text-slate-500">{{ [product.productDomain, product.levelTwo, product.category, product.levelFour].filter(Boolean).join(' / ') || '-' }}</td></tr><tr v-if="!pickerRows.length"><td colspan="4" class="px-3 py-12 text-center text-sm text-slate-400">暂无匹配产品</td></tr></tbody></table></div></div>
          <footer class="flex shrink-0 items-center justify-between gap-3 border-t border-slate-200 px-5 py-3"><span class="text-xs font-semibold text-slate-500">已选择 {{ selectedProductCount }} 个产品</span><button type="button" class="inline-flex h-9 items-center rounded-md bg-blue-600 px-5 text-xs font-semibold text-white hover:bg-blue-700" @click="closeProductPicker">完成选择</button></footer>
        </section>
      </div>

      <div v-if="saveErrorDialog.open" v-floating-layer="floatingLayerBinding('commodity-save-error')" class="fixed inset-0 flex items-center justify-center bg-slate-950/30 p-4" role="alertdialog" aria-modal="true" v-backdrop-dismiss="closeEditorError">
        <section class="w-[min(420px,calc(100vw-32px))] rounded-lg border border-slate-200 bg-white p-5 shadow-2xl" @click.stop>
          <div class="flex items-start gap-3"><div class="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-red-50 text-red-600"><AlertCircle class="h-5 w-5" /></div><div class="min-w-0"><h3 class="text-sm font-bold text-slate-950">{{ saveErrorDialog.title }}</h3><p class="mt-2 whitespace-pre-wrap break-words text-sm leading-6 text-slate-600">{{ saveErrorDialog.message }}</p></div></div>
          <div class="mt-5 flex justify-end"><button type="button" class="inline-flex h-9 items-center rounded-md bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-700" @click="closeEditorError">知道了</button></div>
        </section>
      </div>
    </Teleport>
  </div>
</template>
