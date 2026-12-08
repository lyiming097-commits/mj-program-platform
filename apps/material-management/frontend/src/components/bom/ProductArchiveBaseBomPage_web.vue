<script setup>
import { useModalFocus } from "@/composables/useModalFocus";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import {
  Boxes,
  CheckCircle2,
  LoaderCircle,
  Pencil,
  Plus,
  RotateCcw,
  Save,
  Search,
  Trash2,
  Undo2,
  Upload,
  X,
} from "@lucide/vue";

import { apiDelete, apiGet, apiPatch, apiPost } from "@/api";
import { useProductArchiveWorkspaceContext } from "./ProductArchiveWorkspaceContext_web";
import { vFloatingLayer } from "./floatingLayerDirective";
import ProductArchiveTableFilterMenu from "./ProductArchiveTableFilterMenu_web.vue";
import ProductArchiveStandardBomPage from "./ProductArchiveStandardBomPage_web.vue";

const PAGE_SIZE = 20;
const API_PATH = "/api/material-management/base-bom/";
const MATERIAL_CATEGORY_OPTIONS = ["组件", "零件", "原材料"];
const SUPPLY_TYPE_OPTIONS = ["自制", "外购", "委外"];
const WORKSHOP_PROCESS_OPTIONS = ["钣金下料", "钣金折弯", "钣金五金", "钣金焊接", "钣金喷塑", "木工", "装配"];
const BOM_GROSS_WEIGHT_RATIO = 1.3;
const BOM_WEIGHT_DECIMAL_PLACES = 6;
const LEGACY_WORKSHOP_PROCESS_ALIASES = {
  钣金激光: "钣金下料",
  喷塑: "钣金喷塑",
};
const EXTENDED_TEXT_FIELDS = [
  { key: "newMaterialCode", label: "物料新代码（新BOM系统）", placeholder: "请输入新BOM系统物料代码" },
  { key: "materialFullName", label: "物料全称", placeholder: "请输入物料全称" },
  { key: "materialShortName", label: "物料简称", placeholder: "请输入物料简称" },
  { key: "materialMaterial", label: "材料", placeholder: "请输入材料" },
];
const SUBJECT_FIELDS = [
  { key: "subjectLevelOne", label: "一级科目", placeholder: "请输入一级科目" },
  { key: "subjectLevelTwo", label: "二级科目", placeholder: "请输入二级科目" },
  { key: "subjectLevelThree", label: "三级科目", placeholder: "请输入三级科目" },
];
const EXTENDED_NUMBER_FIELDS = [
  { key: "netWeight", label: "净重", placeholder: "请输入净重" },
  { key: "grossWeight", label: "毛重", placeholder: "请输入毛重" },
  { key: "timedWorkHours", label: "计时工时（时）", placeholder: "请输入计时工时（时）" },
  { key: "timedWorkPrice", label: "计时工价（元）", placeholder: "请输入计时工价（元）" },
  { key: "pieceWorkHours", label: "计件工时（时）", placeholder: "请输入计件工时（时）" },
  { key: "pieceWorkPrice", label: "计件工价（元）", placeholder: "请输入计件工价（元）" },
  { key: "partCycleDays", label: "零件周期（天）", placeholder: "请输入零件周期（天）" },
  { key: "processingTimeHours", label: "加工时间（小时）", placeholder: "请输入加工时间（小时）" },
];
const EXTENDED_FIELDS = [...EXTENDED_TEXT_FIELDS, ...EXTENDED_NUMBER_FIELDS];
const BOM_CONFIRMATION_FIELDS = [
  { prefix: "drawing", label: "图纸确认", confirmedKey: "drawingConfirmed" },
  { prefix: "workshopSample", label: "车间打样确认", confirmedKey: "workshopSampleConfirmed" },
];
const DEFAULT_COMBO_PRODUCT_DOMAIN = "自制设备";
const PRODUCT_BOM_PANEL_BASE = "baseBom";
const PRODUCT_BOM_PANEL_COMBINATION = "bomCombination";

const props = defineProps({
  drawerOnly: {
    type: Boolean,
    default: false,
  },
});

const context = useProductArchiveWorkspaceContext();
const rows = ref([]);
const loading = ref(true);
const loadError = ref("");
const operationError = ref("");
const page = ref(1);
const total = ref(0);
const totalPages = ref(1);
const comboProducts = ref([]);
const comboProductsLoaded = ref(false);
const comboProductListLoading = ref(false);
const comboProductListError = ref("");
const comboProductImageErrorModes = reactive({});
const comboProductSearch = ref("");
const selectedComboProductId = ref("");
const selectedComboGroupId = ref("");
const comboPanelActiveTab = ref(PRODUCT_BOM_PANEL_COMBINATION);
const comboProductLoading = ref(false);
const comboProductError = ref("");
const comboCategoryFilters = reactive({
  productDomain: DEFAULT_COMBO_PRODUCT_DOMAIN,
  levelTwo: "",
  category: "",
  levelFour: "",
});
const recycleMode = ref(false);
const drawerOpen = ref(false);
const materialDrawerPanel = ref(null);
useModalFocus(drawerOpen,materialDrawerPanel,{onEscape:requestCloseDrawer});
const drawerMode = ref("view");
watch(drawerMode, async () => {await nextTick();if(drawerOpen.value)materialDrawerPanel.value?.focus();});
const selectedRow = ref(null);
const detailLoading = ref(false);
const timingFieldsSupported = ref(false);
const saving = ref(false);
const deleting = ref(false);
const restoring = ref(false);
const materialCodeInput = ref(null);
const filters = reactive({
  materialCode: "",
  materialText: "",
  materialCategory: "",
  supplyType: "",
  workshopProcess: "",
  newMaterialCode: "",
  materialFullName: "",
  materialShortName: "",
  materialMaterial: "",
  netWeight: "",
  grossWeight: "",
  timedWorkHours: "",
  timedWorkPrice: "",
  pieceWorkHours: "",
  pieceWorkPrice: "",
  partCycleDays: "",
  processingTimeHours: "",
  remark: "",
});
const draft = reactive({
  materialCode: "",
  drawingNumber: "",
  materialName: "",
  materialSpec: "",
  unit: "",
  materialCategory: "",
  supplyType: "",
  subjectLevelOne: "",
  subjectLevelTwo: "",
  subjectLevelThree: "",
  workshopProcess: [],
  newMaterialCode: "",
  materialFullName: "",
  materialShortName: "",
  materialMaterial: "",
  netWeight: "",
  grossWeight: "",
  timedWorkHours: "",
  timedWorkPrice: "",
  pieceWorkHours: "",
  pieceWorkPrice: "",
  partCycleDays: "",
  processingTimeHours: "",
  remark: "",
  drawingConfirmed: false,
  workshopSampleConfirmed: false,
});
const initialDraft = reactive({
  materialCode: "",
  drawingNumber: "",
  materialName: "",
  materialSpec: "",
  unit: "",
  materialCategory: "",
  supplyType: "",
  subjectLevelOne: "",
  subjectLevelTwo: "",
  subjectLevelThree: "",
  workshopProcess: [],
  newMaterialCode: "",
  materialFullName: "",
  materialShortName: "",
  materialMaterial: "",
  netWeight: "",
  grossWeight: "",
  timedWorkHours: "",
  timedWorkPrice: "",
  pieceWorkHours: "",
  pieceWorkPrice: "",
  partCycleDays: "",
  processingTimeHours: "",
  remark: "",
  drawingConfirmed: false,
  workshopSampleConfirmed: false,
});

let requestSequence = 0;
let detailRequestSequence = 0;
let comboProductListSequence = 0;
let filterTimer = 0;
let handledBaseBomDetailRequestId = 0;

const canManage = computed(() => context.canManageBaseBomManagement.value);
const currentView = computed(() => context.baseBomView?.value || "materials");
const isEditing = computed(() => ["create", "edit"].includes(drawerMode.value));
const hasFilters = computed(() => Object.values(filters).some(value => String(value || "").trim()));
const draftDirty = computed(() => Boolean(
  drawerOpen.value
  && isEditing.value
  && (
    draft.materialCode !== initialDraft.materialCode
    || draft.drawingNumber !== initialDraft.drawingNumber
    || draft.materialName !== initialDraft.materialName
    || draft.materialSpec !== initialDraft.materialSpec
    || draft.unit !== initialDraft.unit
    || draft.materialCategory !== initialDraft.materialCategory
    || draft.supplyType !== initialDraft.supplyType
    || SUBJECT_FIELDS.some(field => draft[field.key] !== initialDraft[field.key])
    || JSON.stringify(draft.workshopProcess) !== JSON.stringify(initialDraft.workshopProcess)
    || EXTENDED_FIELDS.some(field => draft[field.key] !== initialDraft[field.key])
    || draft.remark !== initialDraft.remark
    || BOM_CONFIRMATION_FIELDS.some(field => draft[field.confirmedKey] !== initialDraft[field.confirmedKey])
  )
));
const saveDisabled = computed(() => (
  saving.value
  || !draft.materialCode.trim()
  || !draft.materialName.trim()
));
const visiblePages = computed(() => {
  if (totalPages.value <= 7) return Array.from({ length: totalPages.value }, (_, index) => index + 1);
  const candidates = [...new Set([1, totalPages.value, page.value - 1, page.value, page.value + 1])]
    .filter(value => value >= 1 && value <= totalPages.value)
    .sort((left, right) => left - right);
  const result = [];
  candidates.forEach((value, index) => {
    if (index && value - candidates[index - 1] > 1) result.push(`ellipsis-${value}`);
    result.push(value);
  });
  return result;
});
const recycleButtonClass = computed(() => [
  "inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border px-3 text-sm font-semibold transition-all disabled:cursor-not-allowed disabled:opacity-60",
  recycleMode.value
    ? "border-red-300 bg-red-50 text-red-700 shadow-[0_0_0_3px_rgba(248,113,113,0.18),0_8px_22px_rgba(248,113,113,0.22)] ring-1 ring-red-200"
    : "border-slate-300 bg-white text-slate-700 shadow-sm hover:border-slate-400 hover:bg-slate-50",
]);
const relatedProducts = computed(() => Array.isArray(selectedRow.value?.relatedProducts) ? selectedRow.value.relatedProducts : []);
const initialRelatedProducts = computed(() => relatedProducts.value.filter(product => product.isInitialBomProduct || product.relationType === "新增件"));
const borrowedRelatedProducts = computed(() => relatedProducts.value.filter(product => !(product.isInitialBomProduct || product.relationType === "新增件")));
const allComboProductRows = computed(() => {
  const sourceRows = [
    ...comboProducts.value,
    ...(Array.isArray(context.products?.value) ? context.products.value : []),
  ];
  const byId = new Map();
  sourceRows.forEach(row => {
    const product = normalizeComboProduct(row);
    if (!product.id || product.deleted) return;
    byId.set(product.id, { ...(byId.get(product.id) || {}), ...product });
  });
  return [...byId.values()];
});
const comboDomainOptions = computed(() => {
  const treeRows = Array.isArray(context.productCategoryRows?.value) ? context.productCategoryRows.value : [];
  return uniqueTextOptions([
    ...treeRows.map(item => item.name),
    ...allComboProductRows.value.map(product => product.productDomain),
  ]);
});
const comboLevelTwoOptions = computed(() => {
  const productDomain = String(comboCategoryFilters.productDomain || "").trim();
  if (!productDomain) return [];
  const treeRows = Array.isArray(context.productCategoryRows?.value) ? context.productCategoryRows.value : [];
  const row = treeRows.find(item => item.name === productDomain);
  return uniqueTextOptions([
    ...(row?.children || []).map(item => item.name),
    ...allComboProductRows.value
      .filter(product => product.productDomain === productDomain)
      .map(product => product.levelTwo),
  ]);
});
const comboThirdCategoryOptions = computed(() => {
  const productDomain = String(comboCategoryFilters.productDomain || "").trim();
  const levelTwo = String(comboCategoryFilters.levelTwo || "").trim();
  if (!productDomain || !levelTwo) return [];
  const treeRows = Array.isArray(context.productCategoryRows?.value) ? context.productCategoryRows.value : [];
  const row = treeRows.find(item => item.name === productDomain);
  const child = row?.children?.find(item => item.name === levelTwo);
  return uniqueTextOptions([
    ...(child?.children || []).map(item => item.name),
    ...allComboProductRows.value
      .filter(product => product.productDomain === productDomain && product.levelTwo === levelTwo)
      .map(product => product.category),
  ]);
});
const comboFourthCategoryOptions = computed(() => {
  const { productDomain, levelTwo, category } = comboCategoryFilters;
  if (!productDomain || !levelTwo || !category) return [];
  const treeRows = Array.isArray(context.productCategoryRows?.value) ? context.productCategoryRows.value : [];
  const third = treeRows.find(item => item.name === productDomain)?.children
    ?.find(item => item.name === levelTwo)?.children?.find(item => item.name === category);
  return uniqueTextOptions([
    ...(third?.children || []).map(item => item.name),
    ...allComboProductRows.value
      .filter(product => product.productDomain === productDomain && product.levelTwo === levelTwo && product.category === category)
      .map(product => product.levelFour),
  ]);
});
const comboProductRows = computed(() => {
  const keyword = normalizeKeyword(comboProductSearch.value);
  const productDomain = String(comboCategoryFilters.productDomain || "").trim();
  const levelTwo = String(comboCategoryFilters.levelTwo || "").trim();
  const category = String(comboCategoryFilters.category || "").trim();
  const levelFour = String(comboCategoryFilters.levelFour || "").trim();
  return allComboProductRows.value
    .filter(product => product && !product.deleted)
    .filter(product => {
      if (productDomain && product.productDomain !== productDomain) return false;
      if (levelTwo && product.levelTwo !== levelTwo) return false;
      if (category && product.category !== category) return false;
      if (levelFour && product.levelFour !== levelFour) return false;
      return true;
    })
    .filter(product => {
      if (!keyword) return true;
      return [
        product.id,
        product.kingdeeCode,
        product.name,
        product.shortName,
        product.model,
        product.productDomain,
        product.levelTwo,
        product.category,
        product.levelFour,
      ].some(value => normalizeKeyword(value).includes(keyword));
    });
});
const comboDirectoryLoading = computed(() => Boolean(comboProductListLoading.value || context.productListLoading?.value));
const selectedComboProduct = computed(() => {
  const productId = String(selectedComboProductId.value || "").trim();
  const listedProduct = comboProductRows.value.find(product => product.id === productId);
  return listedProduct ? (context.getProduct?.(productId) || listedProduct) : (comboProductRows.value[0] || null);
});
const selectedComboBomRows = computed(() => Array.isArray(selectedComboProduct.value?.bomRows) ? selectedComboProduct.value.bomRows : []);
const selectedComboAllRows = computed(() => Array.isArray(selectedComboProduct.value?.bomCombinationRows) ? selectedComboProduct.value.bomCombinationRows : []);
const comboGroupOptions = computed(() => (
  context.productBomCombinationGroupOptions?.(selectedComboAllRows.value) || []
));
const selectedComboGroup = computed(() => comboGroupOptions.value.find(group => group.id === selectedComboGroupId.value) || null);
const selectedComboRows = computed(() => (
  context.filterProductBomCombinationsByGroup?.(selectedComboAllRows.value, selectedComboGroupId.value) || selectedComboAllRows.value
));
const canCreateComboForSelectedGroup = computed(() => Boolean(
  selectedComboProduct.value
  && selectedComboBomRows.value.length
  && context.productBomCombinationGroupCanCreate?.(selectedComboGroupId.value)
));
const selectedComboPanelCount = computed(() => (
  comboPanelActiveTab.value === PRODUCT_BOM_PANEL_BASE
    ? selectedComboBomRows.value.length
    : selectedComboRows.value.length
));
function normalizeKeyword(value) {
  return String(value || "").trim().toLowerCase();
}

function uniqueTextOptions(values = []) {
  const seen = new Set();
  return values
    .map(value => String(value || "").trim())
    .filter(Boolean)
    .filter(value => value !== "未分类")
    .filter(value => {
      const key = normalizeKeyword(value);
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
}

function normalizeComboProduct(item = {}) {
  const id = String(item.id || "").trim();
  const kingdeeCode = String(item.kingdeeCode || item.kingdee_code || "").trim();
  return {
    ...item,
    id,
    kingdeeCode,
    name: String(item.name || ""),
    shortName: String(item.shortName || item.short_name || ""),
    model: String(item.model || ""),
    productDomain: String(item.productDomain || item.product_domain || ""),
    levelTwo: String(item.levelTwo || item.level_two || ""),
    category: String(item.category || ""),
    levelFour: String(item.levelFour || item.level_four || ""),
    imageData: String(item.imageData || ""),
    imageThumb: String(item.imageThumb || ""),
    imageTone: String(item.imageTone || "#f8fafc"),
    lifecycle: String(item.lifecycle || ""),
    status: String(item.status || ""),
    deleted: Boolean(item.deleted),
  };
}

function productTitle(product) {
  return product?.shortName || product?.name || product?.id || "-";
}

function productSubtitle(product) {
  return [product?.model, product?.productDomain, product?.levelTwo, product?.category, product?.levelFour].filter(Boolean).join(" / ") || "-";
}

function productCodeText(product) {
  return product?.kingdeeCode || "-";
}

function comboProductListMeta(product) {
  const kingdeeCode = String(product?.kingdeeCode || "").trim();
  const model = String(product?.model || "").trim();
  return [kingdeeCode, model].filter(Boolean).join(" / ") || "-";
}

function comboProductImageKey(product) {
  return [product?.id, product?.imageThumb, product?.imageData].map(value => String(value || "").trim()).join("|");
}

function comboProductImageSrc(product) {
  const key = comboProductImageKey(product);
  const mode = comboProductImageErrorModes[key];
  if (mode === "none") return "";
  return String(product?.imageThumb || "").trim();
}

function handleComboProductImageError(product) {
  const key = comboProductImageKey(product);
  comboProductImageErrorModes[key] = "none";
}

function comboMaterialText(item) {
  return `${item.materialCode || item.materialName || "-"} × ${context.productBomQuantityDisplay?.(item.quantity) || item.quantity || "1"}`;
}

function setComboCategoryFilter(level, value) {
  const nextValue = String(value || "").trim();
  if (level === "productDomain") {
    comboCategoryFilters.productDomain = nextValue;
    comboCategoryFilters.levelTwo = "";
    comboCategoryFilters.category = "";
    comboCategoryFilters.levelFour = "";
  } else if (level === "levelTwo") {
    comboCategoryFilters.levelTwo = nextValue;
    comboCategoryFilters.category = "";
    comboCategoryFilters.levelFour = "";
  } else if (level === "category") {
    comboCategoryFilters.category = nextValue;
    comboCategoryFilters.levelFour = "";
  } else if (level === "levelFour") {
    comboCategoryFilters.levelFour = nextValue;
  }
}

function normalizeRelatedProduct(item = {}) {
  const relationType = String(item.relationType || (item.isInitialBomProduct ? "新增件" : "借用件"));
  const productId = String(item.productId || item.id || "").trim();
  const kingdeeCode = String(item.kingdeeCode || item.kingdee_code || "").trim();
  return {
    id: productId,
    productId,
    kingdeeCode,
    name: String(item.name || ""),
    shortName: String(item.shortName || ""),
    model: String(item.model || ""),
    productDomain: String(item.productDomain || ""),
    levelTwo: String(item.levelTwo || ""),
    category: String(item.category || ""),
    levelFour: String(item.levelFour || item.level_four || ""),
    status: String(item.status || ""),
    lifecycle: String(item.lifecycle || ""),
    standardBomId: Number(item.standardBomId || 0),
    boundAt: String(item.boundAt || ""),
    relationType: relationType === "新增件" ? "新增件" : "借用件",
    isInitialBomProduct: relationType === "新增件" || Boolean(item.isInitialBomProduct),
  };
}

function normalizeRow(item = {}) {
  const deleted = Boolean(item.deleted || item.deletedAt);
  return {
    id: Number(item.id || 0),
    materialCode: String(item.materialCode || ""),
    drawingNumber: String(item.drawingNumber || ""),
    materialName: String(item.materialName || ""),
    materialSpec: String(item.materialSpec || ""),
    unit: String(item.unit || ""),
    materialCategory: MATERIAL_CATEGORY_OPTIONS.includes(String(item.materialCategory || "")) ? String(item.materialCategory || "") : "",
    supplyType: SUPPLY_TYPE_OPTIONS.includes(String(item.supplyType || "")) ? String(item.supplyType || "") : "",
    subjectLevelOne: String(item.subjectLevelOne || ""),
    subjectLevelTwo: String(item.subjectLevelTwo || ""),
    subjectLevelThree: String(item.subjectLevelThree || ""),
    materialStatus: deleted ? "废弃" : "启用",
    workshopProcess: normalizeWorkshopProcesses(item.workshopProcess),
    newMaterialCode: String(item.newMaterialCode || ""),
    materialFullName: String(item.materialFullName || ""),
    materialShortName: String(item.materialShortName || ""),
    materialMaterial: String(item.materialMaterial || ""),
    netWeight: String(item.netWeight ?? ""),
    grossWeight: String(item.grossWeight ?? ""),
    timedWorkHours: String(item.timedWorkHours ?? ""),
    timedWorkPrice: String(item.timedWorkPrice ?? ""),
    pieceWorkHours: String(item.pieceWorkHours ?? ""),
    pieceWorkPrice: String(item.pieceWorkPrice ?? ""),
    partCycleDays: String(item.partCycleDays ?? ""),
    processingTimeHours: String(item.processingTimeHours ?? ""),
    remark: String(item.remark || ""),
    createdBy: String(item.createdBy || ""),
    createdById: String(item.createdById || ""),
    createdAt: String(item.createdAt || ""),
    updatedBy: String(item.updatedBy || ""),
    updatedById: String(item.updatedById || ""),
    updatedAt: String(item.updatedAt || ""),
    deleted,
    deletedAt: String(item.deletedAt || ""),
    revision: String(item.revision || ""),
    drawingConfirmed: normalizeConfirmationFlag(item.drawingConfirmed),
    drawingConfirmedAt: String(item.drawingConfirmedAt || ""),
    drawingConfirmationExpiresAt: String(item.drawingConfirmationExpiresAt || ""),
    drawingConfirmationStatus: String(item.drawingConfirmationStatus || "未确认"),
    drawingConfirmedBy: String(item.drawingConfirmedBy || ""),
    drawingConfirmedById: String(item.drawingConfirmedById || ""),
    drawingConfirmationExpired: normalizeConfirmationFlag(item.drawingConfirmationExpired),
    workshopSampleConfirmed: normalizeConfirmationFlag(item.workshopSampleConfirmed),
    workshopSampleConfirmedAt: String(item.workshopSampleConfirmedAt || ""),
    workshopSampleConfirmationExpiresAt: String(item.workshopSampleConfirmationExpiresAt || ""),
    workshopSampleConfirmationStatus: String(item.workshopSampleConfirmationStatus || "未确认"),
    workshopSampleConfirmedBy: String(item.workshopSampleConfirmedBy || ""),
    workshopSampleConfirmedById: String(item.workshopSampleConfirmedById || ""),
    workshopSampleConfirmationExpired: normalizeConfirmationFlag(item.workshopSampleConfirmationExpired),
    relatedProducts: (Array.isArray(item.relatedProducts) ? item.relatedProducts : []).map(normalizeRelatedProduct),
  };
}

function normalizeConfirmationFlag(value) {
  if (value === true || value === 1) return true;
  return ["1", "true", "yes", "y", "on"].includes(String(value || "").trim().toLowerCase());
}

function confirmationStatus(row, prefix) {
  const expiresAt = row?.[`${prefix}ConfirmationExpiresAt`];
  const expiresTime = expiresAt ? Date.parse(expiresAt) : NaN;
  if (Number.isFinite(expiresTime) && expiresTime <= Date.now()) return "已过期";
  return row?.[`${prefix}Confirmed`] ? "已确认" : (row?.[`${prefix}ConfirmationStatus`] || "未确认");
}

function confirmationStatusClass(status) {
  if (status === "已确认") return "border-emerald-200 bg-emerald-50 text-emerald-700";
  if (status === "已过期") return "border-amber-200 bg-amber-50 text-amber-700";
  return "border-slate-200 bg-slate-50 text-slate-500";
}

function confirmationExpiresText(row, prefix) {
  const expiresAt = row?.[`${prefix}ConfirmationExpiresAt`];
  return expiresAt ? formatDateTime(expiresAt) : "-";
}

function confirmationStatusTitle(row, prefix) {
  const status = confirmationStatus(row, prefix);
  const details = [status];
  const confirmedAt = row?.[`${prefix}ConfirmedAt`];
  const expiresAt = row?.[`${prefix}ConfirmationExpiresAt`];
  const confirmedBy = row?.[`${prefix}ConfirmedBy`];
  if (confirmedAt) details.push(`确认于 ${formatDateTime(confirmedAt)}`);
  if (expiresAt) details.push(`${status === "已过期" ? "过期于" : "有效期至"} ${formatDateTime(expiresAt)}`);
  if (confirmedBy) details.push(`确认人：${confirmedBy}`);
  return details.join(" · ");
}

function draftConfirmationStatus(prefix) {
  return draft[`${prefix}Confirmed`] ? "确认（保存后生效）" : "未确认";
}

function relatedProductName(product) {
  return product.shortName || product.name || product.productId || "-";
}

function relatedProductCategory(product) {
  return [product.productDomain, product.levelTwo, product.category, product.levelFour].filter(Boolean).join(" / ") || "-";
}

function relatedProductCode(product) {
  return product.kingdeeCode || "-";
}

function relatedProductBubbleClass(product) {
  return product?.isInitialBomProduct || product?.relationType === "新增件"
    ? "border-blue-500 bg-blue-100 text-blue-900 ring-2 ring-blue-200 shadow-sm hover:border-blue-600 hover:bg-blue-100"
    : "border-blue-100 bg-blue-50 text-blue-700 hover:border-blue-200 hover:bg-blue-100";
}

function openRelatedProduct(product) {
  const productId = String(product?.id || product?.productId || "").trim();
  if (!productId) {
    context.notify?.("关联产品缺少编号，无法打开详情");
    return;
  }
  const opener = context.openOverlayProductDrawerFromBaseBom || context.openOverlayProductDrawerBomTab || context.openProductDrawerBomTab;
  if (typeof opener !== "function") {
    context.notify?.("当前页面暂不支持打开产品详情");
    return;
  }
  opener({ ...product, id: productId });
}

function formatDateTime(value) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "-";
  const pad = number => String(number).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function displayMaterialField(value) {
  return value === null || value === undefined || String(value) === "" ? "-" : String(value);
}

function defaultGrossWeightFromNetWeight(value) {
  const raw = String(value ?? "").trim();
  if (!raw) return "";
  const netWeight = Number(raw);
  if (!Number.isFinite(netWeight) || netWeight < 0) return "";
  const factor = 10 ** BOM_WEIGHT_DECIMAL_PLACES;
  const rounded = Math.round((netWeight * BOM_GROSS_WEIGHT_RATIO) * factor + Number.EPSILON) / factor;
  return rounded.toFixed(BOM_WEIGHT_DECIMAL_PLACES).replace(/\.?(0+)$/, "");
}

function handleNetWeightInput(event) {
  draft.netWeight = String(event?.target?.value ?? "").trim();
  draft.grossWeight = defaultGrossWeightFromNetWeight(draft.netWeight);
}

function normalizeWorkshopProcesses(value) {
  const rawValues = Array.isArray(value)
    ? value
    : String(value || "").replaceAll("->", "→").split("→");
  const result = [];
  rawValues.forEach(rawValue => {
    const normalized = LEGACY_WORKSHOP_PROCESS_ALIASES[String(rawValue || "").trim()] || String(rawValue || "").trim();
    if (WORKSHOP_PROCESS_OPTIONS.includes(normalized) && !result.includes(normalized)) result.push(normalized);
  });
  return result;
}

function workshopProcessText(value) {
  return normalizeWorkshopProcesses(value).join(" → ");
}

function optionButtonClass(active) {
  return [
    "h-8 rounded-md border px-3 text-xs font-semibold transition-colors",
    active
      ? "border-blue-600 bg-blue-600 text-white shadow-sm"
      : "border-slate-200 bg-white text-slate-600 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700",
  ];
}

function setDraftChoice(key, value) {
  if (!isEditing.value) return;
  draft[key] = value;
}

function addDraftWorkshopProcess(option) {
  if (!isEditing.value || !WORKSHOP_PROCESS_OPTIONS.includes(option) || draft.workshopProcess.includes(option)) return;
  draft.workshopProcess = [...draft.workshopProcess, option];
}

function removeDraftWorkshopProcess(index) {
  if (!isEditing.value) return;
  draft.workshopProcess = draft.workshopProcess.filter((_option, optionIndex) => optionIndex !== index);
}

function assignDraft(row = {}) {
  const values = {
    materialCode: String(row.materialCode || ""),
    drawingNumber: String(row.drawingNumber || ""),
    materialName: String(row.materialName || ""),
    materialSpec: String(row.materialSpec || ""),
    unit: String(row.unit || ""),
    materialCategory: MATERIAL_CATEGORY_OPTIONS.includes(String(row.materialCategory || "")) ? String(row.materialCategory || "") : "",
    supplyType: SUPPLY_TYPE_OPTIONS.includes(String(row.supplyType || "")) ? String(row.supplyType || "") : "",
    subjectLevelOne: String(row.subjectLevelOne || ""),
    subjectLevelTwo: String(row.subjectLevelTwo || ""),
    subjectLevelThree: String(row.subjectLevelThree || ""),
    workshopProcess: normalizeWorkshopProcesses(row.workshopProcess),
    newMaterialCode: String(row.newMaterialCode || ""),
    materialFullName: String(row.materialFullName || ""),
    materialShortName: String(row.materialShortName || ""),
    materialMaterial: String(row.materialMaterial || ""),
    netWeight: String(row.netWeight ?? ""),
    grossWeight: String(row.grossWeight ?? ""),
    timedWorkHours: String(row.timedWorkHours ?? ""),
    timedWorkPrice: String(row.timedWorkPrice ?? ""),
    pieceWorkHours: String(row.pieceWorkHours ?? ""),
    pieceWorkPrice: String(row.pieceWorkPrice ?? ""),
    partCycleDays: String(row.partCycleDays ?? ""),
    processingTimeHours: String(row.processingTimeHours ?? ""),
    remark: String(row.remark || ""),
    drawingConfirmed: normalizeConfirmationFlag(row.drawingConfirmed),
    workshopSampleConfirmed: normalizeConfirmationFlag(row.workshopSampleConfirmed),
  };
  Object.assign(draft, values);
  Object.assign(initialDraft, { ...values, workshopProcess: [...values.workshopProcess] });
}

async function loadRows() {
  window.clearTimeout(filterTimer);
  filterTimer = 0;
  const sequence = ++requestSequence;
  loading.value = true;
  loadError.value = "";
  try {
    const data = await apiGet(API_PATH, {
      page: page.value,
      pageSize: PAGE_SIZE,
      deleted: recycleMode.value ? "1" : "0",
      materialCode: filters.materialCode.trim(),
      materialText: filters.materialText.trim(),
      materialCategory: filters.materialCategory,
      supplyType: filters.supplyType,
      workshopProcess: filters.workshopProcess,
      remark: filters.remark.trim(),
    });
    if (sequence !== requestSequence) return;
    timingFieldsSupported.value = data?.materialTimingFieldsSupported === true;
    rows.value = (Array.isArray(data?.items) ? data.items : []).map(normalizeRow);
    page.value = Math.max(1, Number(data?.page || 1));
    total.value = Math.max(0, Number(data?.total || 0));
    totalPages.value = Math.max(1, Number(data?.totalPages || 1));
    if (selectedRow.value?.id) {
      const refreshed = rows.value.find(row => row.id === selectedRow.value.id);
      if (refreshed && drawerMode.value === "view") {
        selectedRow.value = normalizeRow({
          ...selectedRow.value,
          ...refreshed,
          relatedProducts: selectedRow.value.relatedProducts,
        });
      }
    }
  } catch (error) {
    if (sequence !== requestSequence) return;
    rows.value = [];
    total.value = 0;
    totalPages.value = 1;
    loadError.value = error instanceof Error ? error.message : "物料档案加载失败";
  } finally {
    if (sequence === requestSequence) loading.value = false;
  }
}

function scheduleFilter() {
  window.clearTimeout(filterTimer);
  filterTimer = window.setTimeout(() => {
    page.value = 1;
    loadRows();
  }, 260);
}

function applyFilter() {
  page.value = 1;
  loadRows();
}

function resetFilters() {
  Object.assign(filters, {
    materialCode: "",
    materialText: "",
    materialCategory: "",
    supplyType: "",
    workshopProcess: "",
    remark: "",
  });
  page.value = 1;
  loadRows();
}

function goToPage(nextPage) {
  const normalized = Math.min(totalPages.value, Math.max(1, Number(nextPage || 1)));
  if (normalized === page.value || loading.value) return;
  page.value = normalized;
  loadRows();
}

async function loadComboProductDirectory(force = false) {
  if (props.drawerOnly || currentView.value !== "combinations") return;
  if (comboProductsLoaded.value && !force) return;
  const sequence = ++comboProductListSequence;
  comboProductListLoading.value = true;
  comboProductListError.value = "";
  try {
    const collected = [];
    let nextPage = 1;
    let nextTotalPages = 1;
    do {
      const data = await apiGet("/api/material-management/products/", { page: nextPage, pageSize: 500 });
      if (sequence !== comboProductListSequence) return;
      collected.push(...(Array.isArray(data?.items) ? data.items : []));
      nextTotalPages = Math.max(1, Number(data?.totalPages || 1));
      nextPage += 1;
    } while (nextPage <= nextTotalPages);
    comboProducts.value = collected.map(normalizeComboProduct);
    comboProductsLoaded.value = true;
    if (!selectedComboProductId.value && comboProductRows.value.length) {
      selectedComboProductId.value = comboProductRows.value[0].id;
    }
  } catch (error) {
    if (sequence !== comboProductListSequence) return;
    comboProductListError.value = error instanceof Error ? error.message : "产品列表加载失败";
  } finally {
    if (sequence === comboProductListSequence) comboProductListLoading.value = false;
  }
}

function selectComboProduct(product) {
  const productId = String(product?.id || "").trim();
  if (!productId || selectedComboProductId.value === productId) return;
  selectedComboProductId.value = productId;
}

async function loadSelectedComboProduct(force = false) {
  const productId = String(selectedComboProductId.value || selectedComboProduct.value?.id || "").trim();
  if (!productId) return null;
  comboProductLoading.value = true;
  comboProductError.value = "";
  try {
    const product = await context.loadProductDetail?.(productId, force);
    return product || context.getProduct?.(productId) || null;
  } catch (error) {
    comboProductError.value = error instanceof Error ? error.message : "产品详情加载失败";
    return null;
  } finally {
    comboProductLoading.value = false;
  }
}

async function openSelectedComboCreate() {
  const product = await loadSelectedComboProduct(true);
  if (!product) {
    context.notify?.("请先选择产品");
    return;
  }
  context.openProductBomCombinationCreate?.(product, {
    standalone: true,
    groupId: selectedComboGroupId.value,
  });
}

async function openSelectedComboBind() {
  const product = await loadSelectedComboProduct(true);
  if (!product) {
    context.notify?.("请先选择产品");
    return;
  }
  context.openProductBomBind?.(product, { standalone: true });
}

async function openSelectedComboImport() {
  const product = await loadSelectedComboProduct(true);
  if (!product) {
    context.notify?.("请先选择产品");
    return;
  }
  context.openProductBomImport?.(product, { standalone: true });
}

async function openSelectedComboBaseCreate() {
  const product = await loadSelectedComboProduct(true);
  if (!product) {
    context.notify?.("请先选择产品");
    return;
  }
  context.openProductBomCreate?.(product, { standalone: true });
}

async function openSelectedComboEdit(combination) {
  const product = await loadSelectedComboProduct(true);
  if (!product || !combination) return;
  const latestCombination = (Array.isArray(product.bomCombinationRows) ? product.bomCombinationRows : [])
    .find(item => String(item.id) === String(combination.id));
  context.openProductBomCombinationEdit?.(latestCombination || combination, product, { standalone: true });
}

async function requestDeleteSelectedCombo(combination) {
  const product = await loadSelectedComboProduct(true);
  if (!product || !combination) return;
  const latestCombination = (Array.isArray(product.bomCombinationRows) ? product.bomCombinationRows : [])
    .find(item => String(item.id) === String(combination.id));
  context.requestDeleteProductBomCombination?.(latestCombination || combination, product, { standalone: true });
}

async function saveSelectedComboBomQuantity(material, value) {
  const product = await loadSelectedComboProduct(false);
  if (!product || !material) return;
  context.saveProductBomQuantity?.(material, value, product, { standalone: true });
}

async function requestUnbindSelectedComboBom(material) {
  const product = await loadSelectedComboProduct(true);
  if (!product || !material) return;
  const materialId = Number(material?.id || 0);
  const latestMaterial = (Array.isArray(product.bomRows) ? product.bomRows : [])
    .find(item => Number(item.id || 0) === materialId);
  context.requestUnbindProductBom?.(latestMaterial || material, product, { standalone: true });
}

function sanitizeSelectedComboBomQuantity(event) {
  if (!event?.target) return;
  if (typeof context.sanitizeBomQuantityInput === "function") {
    event.target.value = context.sanitizeBomQuantityInput(event.target.value);
  }
}

function openComboMaterialDetail(material) {
  context.openProductBomMaterialDetail?.(material);
}

function openComboProductDetail() {
  if (!selectedComboProduct.value) return;
  context.openOverlayProductDrawerBomTab?.(selectedComboProduct.value);
}

function openRow(row) {
  const normalized = normalizeRow(row);
  selectedRow.value = normalized;
  drawerMode.value = "view";
  assignDraft(normalized);
  operationError.value = "";
  drawerOpen.value = true;
  loadRowDetail(normalized.id);
}

function openPendingBaseBomMaterialDetail(request) {
  const requestId = Number(request?.requestId || 0);
  const material = request?.material;
  const materialId = Number(material?.id || 0);
  if (!requestId || requestId === handledBaseBomDetailRequestId || !materialId) return;
  handledBaseBomDetailRequestId = requestId;
  recycleMode.value = false;
  openRow(material);
  if (context.pendingBaseBomMaterialDetail?.value?.requestId === requestId) {
    context.pendingBaseBomMaterialDetail.value = null;
  }
}

async function loadRowDetail(rowId) {
  if (!rowId) return;
  const sequence = ++detailRequestSequence;
  detailLoading.value = true;
  try {
    const data = await apiGet(`${API_PATH}${rowId}/`);
    if (sequence !== detailRequestSequence || selectedRow.value?.id !== rowId) return;
    timingFieldsSupported.value = Object.hasOwn(data.item || {}, "partCycleDays") && Object.hasOwn(data.item || {}, "processingTimeHours");
    const normalized = normalizeRow({ ...selectedRow.value, ...(data.item || {}) });
    selectedRow.value = normalized;
    if (drawerMode.value === "view") assignDraft(normalized);
  } catch (error) {
    if (sequence === detailRequestSequence && selectedRow.value?.id === rowId) {
      operationError.value = error instanceof Error ? error.message : "物料详情加载失败";
    }
  } finally {
    if (sequence === detailRequestSequence) detailLoading.value = false;
  }
}

function startCreate() {
  if (!canManage.value || loading.value || recycleMode.value) return;
  selectedRow.value = null;
  drawerMode.value = "create";
  assignDraft();
  operationError.value = "";
  drawerOpen.value = true;
  nextTick(() => materialCodeInput.value?.focus?.());
}

function startEdit() {
  if (!canManage.value || !selectedRow.value || recycleMode.value) return;
  drawerMode.value = "edit";
  assignDraft(selectedRow.value);
  operationError.value = "";
  nextTick(() => materialCodeInput.value?.focus?.());
}

function forceCloseDrawer() {
  detailRequestSequence += 1;
  detailLoading.value = false;
  drawerOpen.value = false;
  drawerMode.value = "view";
  selectedRow.value = null;
  assignDraft();
  operationError.value = "";
  context.reportState?.("material", {dirty:false,busy:false});
}

function requestCloseDrawer() {
  if (saving.value || deleting.value || restoring.value) return;
  if (!draftDirty.value) {
    forceCloseDrawer();
    return;
  }
  context.requestNavigationWithDiscard(forceCloseDrawer);
}

function returnToViewMode() {
  if (!selectedRow.value || drawerMode.value === "create") {
    forceCloseDrawer();
    return;
  }
  drawerMode.value = "view";
  assignDraft(selectedRow.value);
  operationError.value = "";
  context.reportState?.("material", {dirty:false,busy:false});
}

function cancelEdit() {
  if (!draftDirty.value) {
    returnToViewMode();
    return;
  }
  context.requestNavigationWithDiscard(returnToViewMode);
}

async function saveMaterial() {
  if (!canManage.value || saveDisabled.value) return;
  if (!timingFieldsSupported.value && ["partCycleDays", "processingTimeHours"].some(key => draft[key] !== initialDraft[key])) {
    operationError.value = "零件周期和加工时间尚未上线，当前可预览填写，正式部署后可保存。";
    return;
  }
  const wasCreating = drawerMode.value === "create";
  saving.value = true;
  operationError.value = "";
  const payload = {
    materialCode: draft.materialCode.trim(),
    drawingNumber: draft.drawingNumber.trim(),
    materialName: draft.materialName.trim(),
    materialSpec: draft.materialSpec.trim(),
    unit: draft.unit.trim(),
    materialCategory: draft.materialCategory,
    supplyType: draft.supplyType,
    ...Object.fromEntries(SUBJECT_FIELDS.map(field => [field.key, String(draft[field.key] || "").trim()])),
    workshopProcess: draft.workshopProcess,
    remark: draft.remark.trim(),
    ...Object.fromEntries(EXTENDED_FIELDS.map(field => [field.key, String(draft[field.key] || "").trim()])),
  };
  BOM_CONFIRMATION_FIELDS.forEach(field => {
    if (wasCreating || draft[field.confirmedKey] !== initialDraft[field.confirmedKey]) {
      payload[field.confirmedKey] = Boolean(draft[field.confirmedKey]);
    }
  });
  try {
    const data = wasCreating
      ? await apiPost(API_PATH, payload)
      : await apiPatch(`${API_PATH}${selectedRow.value.id}/`, {
          ...payload,
          revision: selectedRow.value.revision,
        });
    selectedRow.value = normalizeRow(data.item || payload);
    context.applyBaseBomMaterialChange?.(selectedRow.value);
    drawerMode.value = "view";
    assignDraft(selectedRow.value);
    context.reportState?.("material", {dirty:false,busy:false});
    context.notify(wasCreating ? "物料已新增" : "物料已保存");
    if (!props.drawerOnly) {
      page.value = 1;
      await loadRows();
    }
  } catch (error) {
    operationError.value = error instanceof Error ? error.message : "物料保存失败";
  } finally {
    saving.value = false;
  }
}

function requestDeleteMaterial() {
  if (!canManage.value || !selectedRow.value || deleting.value) return;
  const row = selectedRow.value;
  context.askConfirm({
    title: "删除物料？",
    message: `确认删除「${row.materialCode} ${row.materialName}」？删除后可在回收站恢复。`,
    confirmText: "删除",
    tone: "danger",
    action: async () => {
      deleting.value = true;
      try {
        const data = await apiDelete(`${API_PATH}${row.id}/`, { body: { revision: row.revision } });
        context.applyBaseBomMaterialChange?.(data.item || { ...row, deleted: true, materialStatus: "废弃" });
        context.notify("物料已删除");
        forceCloseDrawer();
        if (!props.drawerOnly) await loadRows();
      } catch (error) {
        operationError.value = error instanceof Error ? error.message : "物料删除失败";
      } finally {
        deleting.value = false;
      }
    },
  });
}

async function restoreMaterial() {
  if (!canManage.value || !selectedRow.value || restoring.value) return;
  restoring.value = true;
  operationError.value = "";
  try {
    const data = await apiPost(`${API_PATH}${selectedRow.value.id}/restore/`, {
      revision: selectedRow.value.revision,
    });
    context.applyBaseBomMaterialChange?.(data.item || { ...selectedRow.value, deleted: false, deletedAt: "", materialStatus: "启用" });
    context.notify("物料已恢复");
    forceCloseDrawer();
    if (!props.drawerOnly) await loadRows();
  } catch (error) {
    operationError.value = error instanceof Error ? error.message : "物料恢复失败";
  } finally {
    restoring.value = false;
  }
}

function toggleRecycleMode() {
  if (loading.value || isEditing.value) return;
  recycleMode.value = !recycleMode.value;
  page.value = 1;
  forceCloseDrawer();
  loadRows();
}

watch([draftDirty, saving, deleting, restoring], ([dirty, ...pending]) => context.reportState?.("material", {dirty, busy:pending.some(Boolean)}), { immediate: true, flush:"sync" });
watch(() => context.pendingBaseBomMaterialDetail?.value, openPendingBaseBomMaterialDetail, { immediate: true });
watch(comboProductRows, rows => {
  if (currentView.value !== "combinations") return;
  if (!rows.some(product => product.id === selectedComboProductId.value)) {
    selectedComboProductId.value = rows[0]?.id || "";
  }
}, { immediate: true });
watch(comboDomainOptions, options => {
  if (!options.length) return;
  const preferred = options.includes(DEFAULT_COMBO_PRODUCT_DOMAIN) ? DEFAULT_COMBO_PRODUCT_DOMAIN : options[0];
  if (!comboCategoryFilters.productDomain || !options.includes(comboCategoryFilters.productDomain)) {
    comboCategoryFilters.productDomain = preferred || "";
  }
}, { immediate: true });
watch(
  () => comboCategoryFilters.productDomain,
  () => {
    comboCategoryFilters.levelTwo = "";
    comboCategoryFilters.category = "";
    comboCategoryFilters.levelFour = "";
  },
);
watch(comboLevelTwoOptions, options => {
  if (comboCategoryFilters.levelTwo && !options.includes(comboCategoryFilters.levelTwo)) {
    comboCategoryFilters.levelTwo = "";
  }
});
watch(
  () => comboCategoryFilters.levelTwo,
  () => {
    comboCategoryFilters.category = "";
    comboCategoryFilters.levelFour = "";
  },
);
watch(comboThirdCategoryOptions, options => {
  if (comboCategoryFilters.category && !options.includes(comboCategoryFilters.category)) {
    comboCategoryFilters.category = "";
    comboCategoryFilters.levelFour = "";
  }
});
watch(() => comboCategoryFilters.category, () => { comboCategoryFilters.levelFour = ""; });
watch(comboFourthCategoryOptions, options => {
  if (comboCategoryFilters.levelFour && !options.includes(comboCategoryFilters.levelFour)) comboCategoryFilters.levelFour = "";
});
watch(selectedComboProductId, productId => {
  if (currentView.value !== "combinations" || !productId) return;
  loadSelectedComboProduct(true);
});
watch(currentView, view => {
  if (view === "materials" && !rows.value.length) loadRows();
  if (view !== "combinations") return;
  loadComboProductDirectory();
  if (!selectedComboProductId.value && comboProductRows.value.length) {
    selectedComboProductId.value = comboProductRows.value[0].id;
  }
  if (selectedComboProductId.value) loadSelectedComboProduct(true);
  context.loadBomGroupSettings?.();
});
watch(comboGroupOptions, options => {
  if (!options.some(group => group.id === selectedComboGroupId.value)) {
    selectedComboGroupId.value = options[0]?.id || "";
  }
}, { immediate: true });

onMounted(() => {
  if (!props.drawerOnly && currentView.value === "materials") loadRows();
  if (!props.drawerOnly && currentView.value === "combinations") {
    loadComboProductDirectory();
    if (comboProductRows.value.length) selectedComboProductId.value = selectedComboProductId.value || comboProductRows.value[0].id;
    context.loadBomGroupSettings?.();
  }
});

onBeforeUnmount(() => {
  requestSequence += 1;
  comboProductListSequence += 1;
  window.clearTimeout(filterTimer);
  context.reportState?.("material", {dirty:false,busy:false});
});
</script>

<template>
  <div v-if="!props.drawerOnly" class="flex h-full min-h-0 min-w-0 flex-col overflow-hidden bg-white">
    <ProductArchiveStandardBomPage v-if="currentView === 'structures'" />
    <div v-if="currentView === 'materials'" class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-200 px-3 py-2">
      <div class="flex min-w-0 items-center gap-2">
        <div class="truncate text-sm font-semibold text-slate-800">物料档案</div>
        <span v-if="recycleMode" class="rounded-md border border-red-100 bg-red-50 px-2 py-0.5 text-xs font-semibold text-red-600">回收站</span>
      </div>
      <div class="flex shrink-0 items-center gap-2">
        <button type="button" :class="recycleButtonClass" :disabled="loading || isEditing" @click="toggleRecycleMode">
          <Trash2 class="h-4 w-4" />
          {{ recycleMode ? "回收站已选中" : "回收站" }}
        </button>
        <button
          v-if="hasFilters"
          type="button"
          class="inline-flex h-8 items-center gap-1.5 rounded-md border border-amber-400 bg-amber-500 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-amber-600"
          @click="resetFilters"
        >
          <RotateCcw class="h-4 w-4" />
          重置
        </button>
        <button
          v-if="canManage"
          type="button"
          class="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
          :disabled="loading || recycleMode"
          @click="startCreate"
        >
          <Plus class="h-4 w-4" />
          新增物料
        </button>
      </div>
    </div>

    <div v-if="currentView === 'materials' && operationError && !drawerOpen" class="shrink-0 border-b border-red-100 bg-red-50 px-3 py-2 text-center text-xs font-medium text-red-600">
      {{ operationError }}
    </div>

    <div
      v-if="currentView === 'materials'"
      class="product-table-drag-scroll min-w-0 min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing [scrollbar-width:none]"
      @pointerdown="context.startTableLongDrag"
      @click.capture="context.captureTableLongDragClick"
    >
      <table class="visit-grid-table customer-list-table base-bom-list-table w-full min-w-[1440px] table-fixed border-separate border-spacing-0 select-none text-sm">
        <caption class="sr-only">物料档案</caption>
        <colgroup>
          <col class="w-[48px]" />
          <col class="w-[360px]" />
          <col class="w-[150px]" />
          <col class="w-[130px]" />
          <col class="w-[110px]" />
          <col class="w-[130px]" />
          <col class="w-[118px]" />
          <col class="w-[138px]" />
          <col class="w-[260px]" />
        </colgroup>
        <thead class="sticky top-0 z-30 bg-white shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
          <tr class="bg-gray-50 text-center text-xs text-gray-500">
            <th class="base-bom-sequence-head sticky left-0 z-40 border-b border-r border-gray-100 bg-gray-50 px-1 py-1.5 font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]">序号</th>
            <th class="base-bom-material-head sticky left-[48px] z-40 border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]">物料名称 / 物料规格</th>
            <th class="border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 text-center font-semibold">物料代码</th>
            <th class="border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">物料分类</th>
            <th class="border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">来源类型</th>
            <th class="border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">车间工艺</th>
            <th class="border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">图纸确认</th>
            <th class="border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">车间打样确认</th>
            <th class="border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">备注</th>
          </tr>
          <tr class="bg-white text-center text-xs text-gray-500">
            <th class="base-bom-sequence-head sticky left-0 z-40 border-b border-r border-gray-100 bg-white px-1 py-1 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]"></th>
            <th class="base-bom-material-head sticky left-[48px] z-40 border-b border-r border-gray-100 bg-white px-2.5 py-1 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]">
              <input
                v-model.trim="filters.materialText"
                type="search"
                class="h-[30px] w-full rounded-lg border border-slate-200 bg-white px-2 text-xs font-medium text-slate-700 outline-none transition-all placeholder:text-slate-300 focus:border-blue-300 focus:ring-2 focus:ring-blue-100"
                placeholder="搜索物料名称或规格"
                @input="scheduleFilter"
              />
            </th>
            <th class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
              <input
                v-model.trim="filters.materialCode"
                type="search"
                class="h-[30px] w-full rounded-lg border border-slate-200 bg-white px-2 text-center text-xs font-medium text-slate-700 outline-none transition-all placeholder:text-slate-300 focus:border-blue-300 focus:ring-2 focus:ring-blue-100"
                placeholder="搜索代码"
                @input="scheduleFilter"
              />
            </th>
            <th class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
              <ProductArchiveTableFilterMenu
                v-model="filters.materialCategory"
                :options="MATERIAL_CATEGORY_OPTIONS"
                aria-label="物料分类筛选"
                menu-width-class="w-[150px]"
                @change="applyFilter"
              />
            </th>
            <th class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
              <ProductArchiveTableFilterMenu
                v-model="filters.supplyType"
                :options="SUPPLY_TYPE_OPTIONS"
                aria-label="来源类型筛选"
                menu-width-class="w-[130px]"
                @change="applyFilter"
              />
            </th>
            <th class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
              <ProductArchiveTableFilterMenu
                v-model="filters.workshopProcess"
                :options="WORKSHOP_PROCESS_OPTIONS"
                aria-label="车间工艺筛选"
                menu-width-class="w-[150px]"
                @change="applyFilter"
              />
            </th>
            <th class="border-b border-r border-gray-100 bg-white"></th>
            <th class="border-b border-r border-gray-100 bg-white"></th>
            <th v-for="filter in [
              { key: 'remark', placeholder: '搜索备注' },
            ]" :key="filter.key" class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
              <input
                v-model.trim="filters[filter.key]"
                type="search"
                class="h-[30px] w-full rounded-lg border border-slate-200 bg-white px-2 text-xs font-medium text-slate-700 outline-none transition-all placeholder:text-slate-300 focus:border-blue-300 focus:ring-2 focus:ring-blue-100"
                :placeholder="filter.placeholder"
                @input="scheduleFilter"
              />
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="loading">
            <td colspan="9" class="h-72 border-b border-slate-100 text-center text-sm text-slate-400">
              <span class="inline-flex items-center gap-2"><LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />正在加载物料档案...</span>
            </td>
          </tr>
          <tr v-else-if="loadError">
            <td colspan="9" class="h-72 border-b border-slate-100 px-5 text-center">
              <div class="inline-flex flex-col items-center gap-3 text-sm text-rose-700" role="alert">
                <span>{{ loadError }}</span>
                <button type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-rose-200 bg-white px-3 font-medium hover:bg-rose-50" @click="loadRows">
                  <RotateCcw class="h-4 w-4" />重试
                </button>
              </div>
            </td>
          </tr>
          <tr v-else-if="!rows.length">
            <td colspan="9" class="h-72 border-b border-slate-100 text-center text-sm text-slate-400">{{ recycleMode ? "回收站暂无物料" : "暂无物料档案" }}</td>
          </tr>
          <tr
            v-for="(row, index) in rows"
            v-else
            :key="row.id"
            class="customer-list-row group cursor-pointer text-slate-600 transition-colors"
            :class="{ 'is-selected': selectedRow?.id === row.id }"
            tabindex="0"
            role="button"
            :aria-label="`打开物料 ${row.materialCode} 详情`"
            @click="openRow(row)"
            @keydown.enter.prevent="openRow(row)"
          >
            <td class="base-bom-sequence-cell sticky left-0 z-30 border-r border-gray-50 bg-white px-1 py-2 text-center text-[11px] font-semibold text-slate-400 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40">{{ (page - 1) * PAGE_SIZE + index + 1 }}</td>
            <td class="base-bom-material-cell sticky left-[48px] z-20 border-r border-gray-50 bg-white p-0 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]">
              <div class="base-bom-material-copy text-left">
                <div class="base-bom-material-name text-[13px] font-semibold text-slate-800" :title="row.materialName">{{ row.materialName || "-" }}</div>
                <div class="base-bom-material-spec mt-0.5 text-[10px] text-slate-400" :title="row.materialSpec || ''">{{ row.materialSpec || "-" }}</div>
              </div>
            </td>
            <td class="border-r border-gray-50 px-2 py-2 text-center"><div class="truncate text-center text-[12px] font-semibold text-blue-700" :title="row.materialCode">{{ row.materialCode || "-" }}</div></td>
            <td class="border-r border-gray-50 px-3 py-2 text-center text-[13px] text-slate-600">{{ row.materialCategory || "-" }}</td>
            <td class="border-r border-gray-50 px-3 py-2 text-center text-[13px] text-slate-600">{{ row.supplyType || "-" }}</td>
            <td class="border-r border-gray-50 px-3 py-2 text-center text-[13px] text-slate-600">
              <div class="truncate" :title="workshopProcessText(row.workshopProcess)">{{ workshopProcessText(row.workshopProcess) || "-" }}</div>
            </td>
            <td class="border-r border-gray-50 px-2 py-2 text-center">
              <span class="inline-flex rounded border px-2 py-0.5 text-[11px] font-semibold" :class="confirmationStatusClass(confirmationStatus(row, 'drawing'))" :title="confirmationStatusTitle(row, 'drawing')">{{ confirmationStatus(row, 'drawing') }}</span>
            </td>
            <td class="border-r border-gray-50 px-2 py-2 text-center">
              <span class="inline-flex rounded border px-2 py-0.5 text-[11px] font-semibold" :class="confirmationStatusClass(confirmationStatus(row, 'workshopSample'))" :title="confirmationStatusTitle(row, 'workshopSample')">{{ confirmationStatus(row, 'workshopSample') }}</span>
            </td>
            <td class="border-r border-gray-50 px-3 py-2"><div class="truncate text-[13px] text-slate-500" :title="row.remark">{{ row.remark || "-" }}</div></td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="currentView === 'materials' && !loadError" class="relative flex shrink-0 items-center justify-center border-t border-gray-100 bg-white px-4 py-2">
      <div class="absolute left-4 hidden text-xs text-gray-500 sm:block">
        {{ recycleMode ? "回收站" : "共" }} <span class="font-medium text-gray-700">{{ total }}</span> 条 · 每页 {{ PAGE_SIZE }} 条
      </div>
      <div class="flex items-center gap-1 rounded-md border border-slate-100 bg-slate-50 p-0.5">
        <button type="button" class="rounded-[4px] px-2.5 py-1 text-xs text-slate-600 hover:bg-white hover:text-blue-600 disabled:opacity-40" :disabled="loading || page <= 1" @click="goToPage(page - 1)">上一页</button>
        <template v-for="item in visiblePages" :key="item">
          <span v-if="typeof item === 'string'" class="px-1.5 py-1 text-xs text-slate-400">...</span>
          <button
            v-else
            type="button"
            class="min-w-[28px] rounded-[4px] px-1.5 py-1 text-xs font-medium transition-all"
            :class="item === page ? 'bg-white text-blue-600 shadow-sm ring-1 ring-slate-200/50' : 'text-slate-600 hover:bg-white hover:text-blue-600'"
            :aria-current="item === page ? 'page' : undefined"
            :disabled="loading"
            @click="goToPage(item)"
          >{{ item }}</button>
        </template>
        <button type="button" class="rounded-[4px] px-2.5 py-1 text-xs text-slate-600 hover:bg-white hover:text-blue-600 disabled:opacity-40" :disabled="loading || page >= totalPages" @click="goToPage(page + 1)">下一页</button>
      </div>
    </div>

    <div v-if="currentView === 'combinations'" class="grid h-full min-h-0 min-w-0 flex-1 grid-cols-1 overflow-hidden bg-slate-50 xl:grid-cols-[360px_minmax(0,1fr)]">
      <aside class="base-bom-combo-product-sidebar flex min-h-0 flex-col overflow-hidden border-r border-slate-200 bg-white">
        <div class="shrink-0 space-y-2 border-b border-slate-100 p-3">
          <div class="base-bom-combo-product-filter-grid grid grid-cols-2 gap-1.5">
            <ProductArchiveTableFilterMenu
              v-model="comboCategoryFilters.productDomain"
              :options="comboDomainOptions"
              placeholder="全部产品域"
              :searchable="false"
              :clearable="false"
              menu-width-class="w-[180px]"
              aria-label="产品域筛选"
              @change="setComboCategoryFilter('productDomain', $event)"
            />
            <ProductArchiveTableFilterMenu
              v-model="comboCategoryFilters.levelTwo"
              :options="comboLevelTwoOptions"
              placeholder="二级分类"
              :searchable="false"
              menu-width-class="w-[180px]"
              aria-label="二级分类筛选"
              @change="setComboCategoryFilter('levelTwo', $event)"
            />
            <ProductArchiveTableFilterMenu
              v-model="comboCategoryFilters.category"
              :options="comboThirdCategoryOptions"
              placeholder="三级分类"
              :searchable="false"
              menu-width-class="w-[180px]"
              :align-right="true"
              :disabled="!comboCategoryFilters.levelTwo"
              aria-label="三级分类筛选"
              @change="setComboCategoryFilter('category', $event)"
            />
            <ProductArchiveTableFilterMenu
              v-model="comboCategoryFilters.levelFour"
              :options="comboFourthCategoryOptions"
              placeholder="四级分类"
              :searchable="false"
              menu-width-class="w-[180px]"
              :align-right="true"
              :disabled="!comboCategoryFilters.category"
              aria-label="四级分类筛选"
              @change="setComboCategoryFilter('levelFour', $event)"
            />
          </div>
          <label class="flex h-9 items-center gap-2 rounded-md border border-slate-200 bg-white px-3 focus-within:border-blue-300 focus-within:ring-2 focus-within:ring-blue-100">
            <Search class="h-4 w-4 shrink-0 text-slate-400" />
            <input
              v-model.trim="comboProductSearch"
              type="search"
              class="min-w-0 flex-1 border-0 bg-transparent text-sm outline-none placeholder:text-slate-300"
              placeholder="搜索产品名称、型号或编号"
            />
          </label>
        </div>

        <div v-if="comboDirectoryLoading && !comboProductRows.length" class="flex min-h-0 flex-1 items-center justify-center px-4 text-sm font-medium text-slate-400">
          <span class="inline-flex items-center gap-2"><LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />正在加载产品...</span>
        </div>
        <div v-else-if="comboProductListError && !comboProductRows.length" class="flex min-h-0 flex-1 flex-col items-center justify-center gap-3 px-4 text-center text-sm font-medium text-red-600">
          <span>{{ comboProductListError }}</span>
          <button type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-red-200 bg-white px-3 text-xs font-semibold hover:bg-red-50" @click="loadComboProductDirectory(true)">
            <RotateCcw class="h-3.5 w-3.5" />重试
          </button>
        </div>
        <div v-else-if="!comboProductRows.length" class="flex min-h-0 flex-1 items-center justify-center px-4 text-sm font-medium text-slate-400">
          暂无匹配产品
        </div>
        <div v-else class="base-bom-combo-product-list min-h-0 flex-1 overflow-auto p-2" style="scrollbar-width:thin">
          <button
            v-for="product in comboProductRows"
            :key="`combo-product-${product.id}`"
            type="button"
            class="base-bom-combo-product-row group mb-1 flex min-h-[58px] w-full items-center gap-2.5 rounded-md border px-2.5 py-1.5 text-left transition-colors"
            :class="selectedComboProduct?.id === product.id ? 'is-selected' : 'border-transparent text-slate-700 hover:border-slate-200 hover:bg-slate-50'"
            :aria-current="selectedComboProduct?.id === product.id ? 'true' : undefined"
            @click="selectComboProduct(product)"
          >
            <span
              class="base-bom-combo-product-thumbnail flex h-11 w-11 shrink-0 items-center justify-center overflow-hidden rounded-md border border-slate-200 bg-slate-50 text-slate-300"
              :style="{ backgroundColor: product.imageTone }"
            >
              <img
                v-if="comboProductImageSrc(product)"
                :src="comboProductImageSrc(product)"
                alt=""
                loading="lazy"
                decoding="async"
                class="h-full w-full object-cover"
                @error="handleComboProductImageError(product)"
              />
              <Boxes v-else class="h-5 w-5" />
            </span>
            <span class="min-w-0 flex-1">
              <span class="block truncate text-[13px] font-semibold" :title="productTitle(product)">{{ productTitle(product) }}</span>
              <span class="base-bom-combo-product-meta mt-0.5 block truncate text-[11px] text-slate-400" :title="comboProductListMeta(product)">{{ comboProductListMeta(product) }}</span>
            </span>
          </button>
        </div>
      </aside>

      <main class="flex min-h-0 min-w-0 flex-col overflow-hidden bg-white">
        <div v-if="!selectedComboProduct" class="flex min-h-0 flex-1 items-center justify-center text-sm font-medium text-slate-400">
          请先选择产品
        </div>
        <template v-else>
          <header class="shrink-0 border-b border-slate-200 bg-white px-4 py-3">
            <div class="flex flex-wrap items-start justify-between gap-3">
              <div class="min-w-0">
              <div class="flex min-w-0 items-center gap-2">
                <Boxes class="h-5 w-5 shrink-0 text-blue-600" />
                <h2 class="truncate text-base font-bold text-slate-900" :title="productTitle(selectedComboProduct)">{{ productTitle(selectedComboProduct) }}</h2>
                <span v-if="comboProductLoading" class="inline-flex shrink-0 items-center gap-1 rounded-full bg-blue-50 px-2 py-0.5 text-[11px] font-bold text-blue-600">
                  <LoaderCircle class="h-3 w-3 animate-spin" />加载中
                </span>
              </div>
              <div class="mt-1 flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-xs font-semibold text-slate-400">
                <span class="font-mono text-slate-500">{{ productCodeText(selectedComboProduct) }}</span>
                <span class="max-w-[360px] truncate" :title="productSubtitle(selectedComboProduct)">{{ productSubtitle(selectedComboProduct) }}</span>
              </div>
            </div>
            <div class="flex shrink-0 flex-wrap items-center justify-end gap-2">
              <button
                type="button"
                class="inline-flex h-8 items-center gap-1.5 rounded-md border border-blue-200 bg-blue-50 px-3 text-xs font-semibold text-blue-700 transition-colors hover:border-blue-300 hover:bg-blue-100"
                @click="openComboProductDetail"
              >
                <Boxes class="h-3.5 w-3.5" />
                打开产品
              </button>
            </div>
          </div>
        </header>

          <div v-if="comboProductError" class="shrink-0 border-b border-red-100 bg-red-50 px-4 py-2 text-center text-xs font-semibold text-red-600">
            {{ comboProductError }}
            <button type="button" class="ml-2 underline underline-offset-2" @click="loadSelectedComboProduct(true)">重试</button>
          </div>

          <div class="flex min-h-0 flex-1 flex-col overflow-hidden bg-white">
            <div class="flex min-h-0 flex-1 flex-col overflow-hidden bg-white">
              <div class="shrink-0 border-b border-slate-200 bg-white px-4 py-3">
                <div class="mb-3 flex w-fit items-center gap-1 rounded-md border border-slate-200 bg-slate-50 p-1">
                  <button
                    type="button"
                    class="h-8 rounded-[4px] px-4 text-xs font-semibold transition-all"
                    :class="comboPanelActiveTab === PRODUCT_BOM_PANEL_COMBINATION ? 'bg-white text-blue-700 shadow-sm ring-1 ring-slate-200/70' : 'text-slate-500 hover:bg-white/70 hover:text-blue-700'"
                    @click="comboPanelActiveTab = PRODUCT_BOM_PANEL_COMBINATION"
                  >
                    BOM组合
                  </button>
                  <button
                    type="button"
                    class="h-8 rounded-[4px] px-4 text-xs font-semibold transition-all"
                    :class="comboPanelActiveTab === PRODUCT_BOM_PANEL_BASE ? 'bg-white text-blue-700 shadow-sm ring-1 ring-slate-200/70' : 'text-slate-500 hover:bg-white/70 hover:text-blue-700'"
                    @click="comboPanelActiveTab = PRODUCT_BOM_PANEL_BASE"
                  >
                    产品BOM
                  </button>
                </div>
                <div class="flex flex-wrap items-center justify-between gap-3">
                  <div class="flex min-w-0 items-center gap-2">
                    <span class="h-3.5 w-1 rounded-sm bg-blue-600"></span>
                    <Boxes class="h-4 w-4 text-blue-600" />
                    <h3 class="text-[15px] font-semibold text-gray-900">{{ comboPanelActiveTab === PRODUCT_BOM_PANEL_BASE ? '产品BOM' : 'BOM组合' }}</h3>
                    <span class="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-bold text-slate-500">{{ selectedComboPanelCount }} 项</span>
                    <span v-if="comboPanelActiveTab === PRODUCT_BOM_PANEL_COMBINATION && selectedComboGroup" class="max-w-[220px] truncate rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[11px] font-semibold text-slate-500" :title="selectedComboGroup.name">
                      {{ selectedComboGroup.name }}
                    </span>
                  </div>
	                  <div v-if="comboPanelActiveTab === PRODUCT_BOM_PANEL_COMBINATION" class="flex shrink-0 flex-wrap items-center gap-2">
                    <span v-if="!comboGroupOptions.length" class="text-xs font-semibold text-amber-600">暂无BOM部门，请先在系统设置配置</span>
                    <label class="inline-flex h-8 items-center gap-2 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-semibold text-slate-500">
                      <span class="shrink-0">BOM部门</span>
                      <select
                        v-model="selectedComboGroupId"
                        class="h-6 min-w-[150px] max-w-[220px] rounded border border-slate-200 bg-slate-50 px-2 text-xs font-semibold text-slate-700 outline-none transition-colors focus:border-blue-300 focus:bg-white focus:ring-2 focus:ring-blue-100 disabled:text-slate-400"
                        :disabled="!comboGroupOptions.length"
                      >
                        <option v-if="!comboGroupOptions.length" value="">暂无BOM部门</option>
                        <option v-for="group in comboGroupOptions" :key="`combo-page-group-${group.id}`" :value="group.id">
                          {{ group.name }}（{{ group.count }}）
                        </option>
                      </select>
                    </label>
                    <button
                      type="button"
                      class="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300"
                      :disabled="comboProductLoading || !canCreateComboForSelectedGroup"
	                    :title="!selectedComboBomRows.length ? '请先维护当前产品BOM' : (!canCreateComboForSelectedGroup ? '请选择可维护的BOM部门' : '新增BOM组合')"
                      @click="openSelectedComboCreate"
                    >
                      <Plus class="h-3.5 w-3.5" />
                      新增BOM组合
                    </button>
                  </div>
                </div>
              </div>

              <div
                v-if="comboPanelActiveTab === PRODUCT_BOM_PANEL_BASE"
                class="product-table-drag-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing [scrollbar-width:none]"
                @pointerdown="context.startTableLongDrag"
                @click.capture="context.captureTableLongDragClick"
              >
	                <table class="base-bom-combo-grid-table w-full min-w-[900px] table-fixed border-separate border-spacing-0 text-sm">
                  <caption class="sr-only">当前产品的产品BOM</caption>
                  <colgroup>
                    <col class="w-[52px]" />
                    <col class="w-[300px]" />
                    <col class="w-[150px]" />
                    <col class="w-[96px]" />
                    <col class="w-[88px]" />
	                    <col class="w-[110px]" />
                  </colgroup>
                  <thead class="sticky top-0 z-30 text-slate-700">
                    <tr>
                      <th class="combo-sequence-head border-b border-r border-slate-200 px-2 py-2 text-center">序号</th>
                      <th class="combo-material-head border-b border-r border-slate-200 px-3 py-2 text-center">物料名称 / 物料规格</th>
                      <th class="border-b border-r border-slate-200 px-3 py-2 text-center">物料代码</th>
                      <th class="border-b border-r border-slate-200 px-3 py-2 text-center">物料分类</th>
                      <th class="border-b border-r border-slate-200 px-3 py-2 text-center">来源类型</th>
	                      <th class="border-b border-slate-200 px-3 py-2 text-center">合计数量</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr
                      v-for="(material, index) in selectedComboBomRows"
                      :key="`${material.materialId || material.id}-${index}-combo-bom-row`"
                      class="base-bom-combo-table-row cursor-pointer text-left text-sm text-slate-700 transition-colors"
                      :class="{ 'is-discarded': material.deleted }"
                      role="button"
                      tabindex="0"
                      :aria-label="`打开产品BOM ${material.materialCode || material.materialName || index + 1} 详情`"
                      title="点击打开产品BOM详情"
                      @click="openComboMaterialDetail(material)"
                      @keydown.enter.prevent="openComboMaterialDetail(material)"
                    >
                      <td class="combo-sequence-cell border-b border-r border-slate-100 px-2 py-2 text-center text-xs font-semibold text-slate-400">{{ index + 1 }}</td>
                      <td class="combo-material-cell border-b border-r border-slate-100 px-3 py-2">
                        <div class="combo-material-copy min-w-0">
                          <div class="truncate font-semibold text-slate-900" :title="material.materialName">{{ material.materialName || '-' }}</div>
                          <div class="mt-0.5 truncate text-[11px] text-slate-400" :title="material.materialSpec">{{ material.materialSpec || '-' }}</div>
                        </div>
                      </td>
                      <td class="border-b border-r border-slate-100 px-3 py-2 text-center"><div class="truncate font-mono text-xs font-semibold text-blue-700" :title="material.materialCode">{{ material.materialCode || '-' }}</div></td>
                      <td class="border-b border-r border-slate-100 px-2 py-2 text-center text-xs font-semibold text-slate-600">{{ material.materialCategory || '-' }}</td>
                      <td class="border-b border-r border-slate-100 px-3 py-2 text-center text-xs font-semibold text-slate-500">{{ material.supplyType || '-' }}</td>
	                      <td class="border-b border-slate-100 px-2 py-2 text-center text-xs font-semibold text-slate-600">{{ context.productBomQuantityDisplay?.(material.quantity) || '1' }}</td>
                    </tr>
                    <tr v-if="!selectedComboBomRows.length">
	                      <td colspan="6" class="border-b border-slate-100 py-12 text-center text-sm font-medium text-slate-400">当前产品暂无产品BOM</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div
                v-else
                class="product-table-drag-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing [scrollbar-width:none]"
                @pointerdown="context.startTableLongDrag"
                @click.capture="context.captureTableLongDragClick"
              >
                <table class="base-bom-combo-grid-table w-full min-w-[980px] table-fixed border-separate border-spacing-0 text-sm">
                  <caption class="sr-only">当前产品BOM组合</caption>
                  <colgroup>
                    <col class="w-[52px]" />
                    <col class="w-[250px]" />
                    <col class="w-[360px]" />
                    <col class="w-[120px]" />
                    <col class="w-[130px]" />
                    <col class="w-[116px]" />
                  </colgroup>
                  <thead class="sticky top-0 z-30 text-slate-700">
                    <tr>
                      <th class="combo-sequence-head border-b border-r border-slate-200 px-2 py-2 text-center">序号</th>
                      <th class="combo-material-head border-b border-r border-slate-200 px-3 py-2 text-center">组合名称</th>
                      <th class="border-b border-r border-slate-200 px-3 py-2 text-center">组合物料</th>
                      <th class="border-b border-r border-slate-200 px-3 py-2 text-center">明细数</th>
                      <th class="border-b border-r border-slate-200 px-3 py-2 text-center">更新时间</th>
                      <th class="border-b border-slate-200 px-3 py-2 text-center">操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr
                      v-for="(combination, index) in selectedComboRows"
                      :key="`${combination.id}-combo-page-combination-row`"
                      class="base-bom-combo-table-row text-sm text-slate-700 transition-colors"
                    >
                      <td class="combo-sequence-cell border-b border-r border-slate-100 px-2 py-2 text-center text-xs font-semibold text-slate-400">{{ index + 1 }}</td>
                      <td class="combo-material-cell border-b border-r border-slate-100 px-3 py-2">
                        <div class="truncate font-semibold text-slate-900" :title="combination.name">{{ combination.name || '-' }}</div>
                        <div class="mt-0.5 truncate text-xs text-slate-400" :title="combination.remark">{{ combination.remark || '-' }}</div>
                        <div class="mt-1 flex min-w-0 flex-wrap gap-1.5">
                          <span class="max-w-[150px] truncate rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[11px] font-semibold text-slate-500" :title="combination.bomGroupName || context.productBomCombinationGroupName?.(combination.bomGroupId)">
                            {{ combination.bomGroupName || context.productBomCombinationGroupName?.(combination.bomGroupId) }}
                          </span>
                          <span
                            v-if="context.productBomCombinationWarningCount?.(combination)"
                            class="rounded border border-amber-200 bg-amber-50 px-1.5 py-0.5 text-[11px] font-bold text-amber-700"
                            :title="context.productBomCombinationWarningText?.(combination)"
                          >
                            超量 {{ context.productBomCombinationWarningCount?.(combination) }}
                          </span>
                        </div>
                      </td>
                      <td class="border-b border-r border-slate-100 px-3 py-2">
                        <div class="flex flex-wrap gap-1.5">
                          <span
                            v-for="item in combination.items.slice(0, 4)"
                            :key="`${combination.id}-${item.materialId || item.id}`"
                            class="max-w-[190px] truncate rounded-full px-2 py-0.5 text-[11px] font-semibold"
                            :class="context.productBomCombinationItemHasWarning?.(combination, item) ? 'bg-amber-50 text-amber-700 ring-1 ring-amber-200' : 'bg-blue-50 text-blue-700'"
                            :title="comboMaterialText(item)"
                          >
                            {{ comboMaterialText(item) }}
                          </span>
                          <span v-if="combination.items.length > 4" class="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-500">+{{ combination.items.length - 4 }}</span>
                        </div>
                      </td>
                      <td class="border-b border-r border-slate-100 px-3 py-2 text-center text-xs font-semibold text-slate-500">{{ combination.items.length }}</td>
                      <td class="border-b border-r border-slate-100 px-3 py-2 text-center font-mono text-[11px] text-slate-500">{{ context.formatShortDateTime?.(combination.updatedAt) || '-' }}</td>
                      <td class="border-b border-slate-100 px-2 py-2 text-center">
                        <div class="flex items-center justify-center gap-1">
                          <button
                            v-if="context.productBomCombinationCanEdit?.(combination)"
                            type="button"
                            class="inline-flex h-7 items-center justify-center rounded-md border border-blue-200 bg-blue-50 px-2 text-xs font-semibold text-blue-600 transition-colors hover:bg-blue-100"
                            @click="openSelectedComboEdit(combination)"
                          >
                            编辑
                          </button>
                          <button
                            v-if="context.productBomCombinationCanEdit?.(combination)"
                            type="button"
                            class="inline-flex h-7 items-center justify-center rounded-md border border-red-200 bg-red-50 px-2 text-xs font-semibold text-red-600 transition-colors hover:bg-red-100"
                            @click="requestDeleteSelectedCombo(combination)"
                          >
                            删除
                          </button>
                          <span v-if="!context.productBomCombinationCanEdit?.(combination)" class="text-xs font-medium text-slate-400">-</span>
                        </div>
                      </td>
                    </tr>
                    <tr v-if="!selectedComboRows.length">
                      <td colspan="6" class="border-b border-slate-100 py-12 text-center text-sm font-medium text-slate-400">{{ selectedComboGroup ? '当前BOM部门暂无BOM组合' : '暂无BOM组合' }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </template>
      </main>
    </div>
  </div>

    <Teleport to="body">
      <div v-if="drawerOpen" v-floating-layer="context.floatingLayerBinding('baseBomDetail')" class="bom-migrated fixed inset-0 flex justify-end bg-slate-950/25" role="dialog" aria-modal="true" aria-labelledby="base-bom-drawer-title" v-backdrop-dismiss="requestCloseDrawer">
        <aside ref="materialDrawerPanel" tabindex="-1" class="crm-drawer-slide-in flex h-full w-full min-w-0 flex-col bg-white shadow-2xl sm:w-[92vw] lg:w-[68vw] lg:max-w-[1180px]" @click.stop @keydown.esc.stop.prevent="requestCloseDrawer">
          <header class="z-10 flex shrink-0 items-center justify-between gap-3 border-b border-slate-200 bg-white px-5 py-4">
            <div class="flex min-w-0 items-center gap-3">
              <div class="flex h-11 w-11 shrink-0 items-center justify-center rounded-md border border-blue-100 bg-blue-50 text-blue-700"><Boxes class="h-5 w-5" /></div>
              <div class="min-w-0">
                <div class="flex min-w-0 items-center gap-2">
                  <h2 id="base-bom-drawer-title" class="min-w-0 truncate text-base font-semibold text-slate-900">{{ drawerMode === 'create' ? '新增产品BOM物料' : (selectedRow?.materialName || '产品BOM物料') }}</h2>
                  <span
                    v-if="drawerMode !== 'create'"
                    class="shrink-0 rounded-full px-2 py-0.5 text-[11px] font-bold"
                    :class="selectedRow?.deleted ? 'bg-slate-100 text-slate-500' : 'bg-emerald-100 text-emerald-700'"
                  >
                    {{ selectedRow?.deleted ? '废弃' : '启用' }}
                  </span>
                </div>
                <p class="mt-0.5 truncate text-xs text-slate-400">{{ drawerMode === 'create' ? '待保存' : (selectedRow?.materialCode || '-') }}</p>
              </div>
            </div>
            <button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700" title="关闭" @click="requestCloseDrawer"><X class="h-5 w-5" /></button>
          </header>

          <div class="min-h-0 flex-1 overflow-auto bg-[#F6F7F9] p-5" style="scrollbar-width:thin">
            <div v-if="operationError" class="mb-4 rounded-md border border-red-100 bg-red-50 px-3 py-2 text-sm font-medium text-red-600">{{ operationError }}</div>
            <section v-if="drawerMode !== 'create'" class="mb-4 rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              <div class="mb-4 flex items-center gap-2">
                <span class="h-4 w-1 rounded-full bg-blue-600"></span>
                <Pencil class="h-4 w-4 text-blue-600" />
                <h3 class="text-sm font-bold text-slate-900">记录信息</h3>
              </div>
              <div class="grid grid-cols-1 gap-4 lg:grid-cols-4">
                <div>
                  <div class="mb-1.5 text-xs font-semibold text-slate-600">创建人</div>
                  <div class="h-9 truncate rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-600">{{ selectedRow?.createdBy || '-' }}</div>
                </div>
                <div>
                  <div class="mb-1.5 text-xs font-semibold text-slate-600">创建时间</div>
                  <div class="h-9 truncate rounded-md border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-xs text-slate-600">{{ formatDateTime(selectedRow?.createdAt) }}</div>
                </div>
                <div>
                  <div class="mb-1.5 text-xs font-semibold text-slate-600">最近更新人</div>
                  <div class="h-9 truncate rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-600">{{ selectedRow?.updatedBy || '-' }}</div>
                </div>
                <div>
                  <div class="mb-1.5 text-xs font-semibold text-slate-600">更新时间</div>
                  <div class="h-9 truncate rounded-md border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-xs text-slate-600">{{ formatDateTime(selectedRow?.updatedAt) }}</div>
                </div>
              </div>
            </section>

            <section class="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              <div class="mb-5 flex items-center gap-2">
                <span class="h-4 w-1 rounded-full bg-blue-600"></span>
                <Boxes class="h-4 w-4 text-blue-600" />
                <h3 class="text-sm font-bold text-slate-900">基础资料</h3>
              </div>

              <div class="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <label class="block lg:col-span-2">
                  <span class="mb-1.5 block text-xs font-semibold text-slate-600">物料名称 <b v-if="isEditing" class="text-red-500">*</b></span>
                  <input v-if="isEditing" v-model.trim="draft.materialName" maxlength="255" class="h-9 w-full rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 outline-none transition-colors focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="请输入物料名称" />
                  <div v-else class="min-h-9 truncate rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-semibold text-slate-800">{{ selectedRow?.materialName || '-' }}</div>
                </label>

                <label class="block">
                  <span class="mb-1.5 block text-xs font-semibold text-slate-600">物料代码 <b v-if="isEditing" class="text-red-500">*</b></span>
                  <input v-if="isEditing" ref="materialCodeInput" v-model.trim="draft.materialCode" maxlength="128" class="h-9 w-full rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 outline-none transition-colors focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="请输入物料代码" />
                  <div v-else class="min-h-9 truncate rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-semibold text-blue-700">{{ selectedRow?.materialCode || '-' }}</div>
                </label>

                <label class="block">
                  <span class="mb-1.5 block text-xs font-semibold text-slate-600">物料规格</span>
                  <input v-if="isEditing" v-model.trim="draft.materialSpec" maxlength="500" class="h-9 w-full rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 outline-none transition-colors focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="请输入物料规格" />
                  <div v-else class="min-h-9 truncate rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-medium text-slate-700" :title="selectedRow?.materialSpec || ''">{{ selectedRow?.materialSpec || '-' }}</div>
                </label>

                <div class="lg:col-span-2 grid grid-cols-1 gap-4 lg:grid-cols-4">
                  <label class="block">
                    <span class="mb-1.5 block text-xs font-semibold text-slate-600">单位</span>
                    <input v-if="isEditing" v-model.trim="draft.unit" maxlength="32" class="h-9 w-full rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 outline-none transition-colors focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="例如：件、套、kg" />
                    <div v-else class="min-h-9 truncate rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-medium text-slate-700">{{ selectedRow?.unit || '-' }}</div>
                  </label>

                  <div>
                    <div class="mb-1.5 text-xs font-semibold text-slate-600">物料分类</div>
                    <div v-if="isEditing" class="flex flex-wrap gap-2">
                      <button
                        v-for="option in MATERIAL_CATEGORY_OPTIONS"
                        :key="`material-category-${option}`"
                        type="button"
                        :class="optionButtonClass(draft.materialCategory === option)"
                        @click="setDraftChoice('materialCategory', option)"
                      >
                        {{ option }}
                      </button>
                    </div>
                    <div v-else class="min-h-9 truncate rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-medium text-slate-700">{{ selectedRow?.materialCategory || '-' }}</div>
                  </div>

                  <div>
                    <div class="mb-1.5 text-xs font-semibold text-slate-600">来源类型</div>
                    <div v-if="isEditing" class="flex flex-wrap gap-2">
                      <button
                        v-for="option in SUPPLY_TYPE_OPTIONS"
                        :key="`supply-type-${option}`"
                        type="button"
                        :class="optionButtonClass(draft.supplyType === option)"
                        @click="setDraftChoice('supplyType', option)"
                      >
                        {{ option }}
                      </button>
                    </div>
                    <div v-else class="min-h-9 truncate rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-medium text-slate-700">{{ selectedRow?.supplyType || '-' }}</div>
                  </div>

                </div>

                <div class="lg:col-span-2">
                  <div class="mb-1.5 text-xs font-semibold text-slate-600">车间工艺</div>
                  <div v-if="isEditing" class="min-h-9 rounded-md border border-slate-200 bg-white px-3 py-2" aria-label="车间工艺多选">
                    <div class="flex min-h-7 flex-wrap items-center gap-y-2">
                      <template v-for="(option, index) in draft.workshopProcess" :key="`selected-workshop-process-${option}`">
                        <span v-if="index" class="mx-1 shrink-0 text-sm font-bold text-slate-300" aria-hidden="true">→</span>
                        <span class="inline-flex h-7 shrink-0 items-center gap-1 rounded-full border border-blue-200 bg-blue-50 pl-2.5 pr-1 text-xs font-semibold text-blue-700">
                          {{ option }}
                          <button
                            type="button"
                            class="inline-flex h-5 w-5 items-center justify-center rounded-full text-blue-400 transition-colors hover:bg-blue-100 hover:text-blue-700"
                            :title="`移除${option}`"
                            :aria-label="`移除${option}`"
                            @click.stop="removeDraftWorkshopProcess(index)"
                          >
                            <X class="h-3.5 w-3.5" />
                          </button>
                        </span>
                      </template>
                      <span v-if="!draft.workshopProcess.length" class="text-xs font-medium text-slate-400">暂未选择</span>
                    </div>
                    <div class="mt-2 flex min-h-8 flex-wrap items-center gap-2 border-t border-slate-100 pt-2">
                      <template v-for="option in WORKSHOP_PROCESS_OPTIONS" :key="`available-workshop-process-${option}`">
                        <button
                          v-if="!draft.workshopProcess.includes(option)"
                          type="button"
                          class="inline-flex h-7 items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2.5 text-xs font-semibold text-slate-600 transition-colors hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700"
                          :aria-label="`添加${option}`"
                          @click="addDraftWorkshopProcess(option)"
                        >
                          <Plus class="h-3.5 w-3.5" />
                          {{ option }}
                        </button>
                      </template>
                      <span v-if="draft.workshopProcess.length === WORKSHOP_PROCESS_OPTIONS.length" class="text-xs font-medium text-slate-400">已添加全部工艺</span>
                    </div>
                  </div>
                  <div v-else class="min-h-9 rounded-md border border-slate-200 bg-slate-50 px-3 py-2" :title="workshopProcessText(selectedRow?.workshopProcess)">
                    <div v-if="selectedRow?.workshopProcess?.length" class="flex flex-wrap items-center gap-y-2">
                      <template v-for="(option, index) in selectedRow.workshopProcess" :key="`view-workshop-process-${option}`">
                        <span v-if="index" class="mx-1 shrink-0 text-sm font-bold text-slate-300" aria-hidden="true">→</span>
                        <span class="inline-flex h-7 shrink-0 items-center rounded-full border border-blue-100 bg-blue-50 px-2.5 text-xs font-semibold text-blue-700">{{ option }}</span>
                      </template>
                    </div>
                    <span v-else class="text-sm font-medium text-slate-400">-</span>
                  </div>
                </div>

                <div class="lg:col-span-2 border-t border-slate-100 pt-4">
                  <div class="mb-3 text-xs font-bold text-slate-700">物料科目</div>
                  <div class="grid grid-cols-1 gap-4 lg:grid-cols-3">
                    <label v-for="field in SUBJECT_FIELDS" :key="field.key" class="block">
                      <span class="mb-1.5 block text-xs font-semibold text-slate-600">{{ field.label }}</span>
                      <input v-if="isEditing" v-model.trim="draft[field.key]" maxlength="128" class="h-9 w-full rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 outline-none transition-colors focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :placeholder="field.placeholder" />
                      <div v-else class="min-h-9 truncate rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-medium text-slate-700" :title="selectedRow?.[field.key] || ''">{{ displayMaterialField(selectedRow?.[field.key]) }}</div>
                    </label>
                  </div>
                </div>

                <div class="lg:col-span-2 border-t border-slate-100 pt-4">
                  <div class="mb-3 text-xs font-bold text-slate-700">扩展资料</div>
                  <div class="grid grid-cols-1 gap-4 lg:grid-cols-4">
                    <label v-for="field in EXTENDED_TEXT_FIELDS" :key="field.key" class="block">
                      <span class="mb-1.5 block text-xs font-semibold text-slate-600">{{ field.label }}</span>
                      <input v-if="isEditing" v-model.trim="draft[field.key]" :maxlength="field.key === 'newMaterialCode' ? 128 : 255" class="h-9 w-full rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 outline-none transition-colors focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :placeholder="field.placeholder" />
                      <div v-else class="min-h-9 truncate rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-medium text-slate-700" :title="selectedRow?.[field.key] || ''">{{ displayMaterialField(selectedRow?.[field.key]) }}</div>
                    </label>
                  </div>
                  <div class="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-4">
                    <label v-for="field in EXTENDED_NUMBER_FIELDS" :key="field.key" class="block">
                      <span class="mb-1.5 block text-xs font-semibold text-slate-600">{{ field.label }}</span>
                      <input v-if="isEditing && field.key === 'netWeight'" :value="draft[field.key]" type="text" inputmode="decimal" maxlength="32" class="h-9 w-full rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 outline-none transition-colors focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :placeholder="field.placeholder" @input="handleNetWeightInput" />
                      <input v-else-if="isEditing" v-model.trim="draft[field.key]" type="text" inputmode="decimal" maxlength="32" class="h-9 w-full rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 outline-none transition-colors focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :placeholder="field.placeholder" />
                      <div v-else class="min-h-9 truncate rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-medium text-slate-700" :title="selectedRow?.[field.key] || ''">{{ displayMaterialField(selectedRow?.[field.key]) }}</div>
                    </label>
                  </div>
                </div>

                <label class="block lg:col-span-2">
                  <span class="mb-1.5 block text-xs font-semibold text-slate-600">备注</span>
                  <textarea v-if="isEditing" v-model.trim="draft.remark" maxlength="5000" rows="6" class="min-h-[132px] w-full resize-y rounded-md border border-slate-200 bg-white px-3 py-2 text-sm leading-6 text-slate-800 outline-none transition-colors focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="请输入备注"></textarea>
                  <div v-else class="min-h-[132px] whitespace-pre-wrap break-words rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm leading-6 text-slate-700">{{ selectedRow?.remark || '-' }}</div>
                </label>
              </div>
            </section>

            <section class="mt-4 rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
                <div class="flex items-center gap-2">
                  <span class="h-4 w-1 rounded-full bg-blue-600"></span>
                  <CheckCircle2 class="h-4 w-4 text-blue-600" />
                  <h3 class="text-sm font-bold text-slate-900">确认状态</h3>
                </div>
                <span class="rounded-full bg-blue-50 px-2.5 py-1 text-[11px] font-semibold text-blue-700">确认有效期 6 个月</span>
              </div>
              <div class="grid grid-cols-1 gap-3 xl:grid-cols-2">
                <div v-for="field in BOM_CONFIRMATION_FIELDS" :key="`bom-confirmation-detail-${field.prefix}`" class="rounded-md border border-slate-200 bg-slate-50/70 px-3 py-3">
                  <div class="flex items-center justify-between gap-3">
                    <span class="text-sm font-semibold text-slate-800">{{ field.label }}</span>
                    <span
                      v-if="!isEditing"
                      class="inline-flex rounded border px-2 py-0.5 text-[11px] font-semibold"
                      :class="confirmationStatusClass(confirmationStatus(selectedRow, field.prefix))"
                      :title="confirmationStatusTitle(selectedRow, field.prefix)"
                    >
                      {{ confirmationStatus(selectedRow, field.prefix) }}
                    </span>
                  </div>
                  <label v-if="isEditing" class="mt-3 flex cursor-pointer items-center gap-2 text-xs font-semibold text-slate-600">
                    <input v-model="draft[field.confirmedKey]" type="checkbox" class="h-4 w-4 rounded border-slate-300 text-blue-600 accent-blue-600" />
                    <span>{{ draftConfirmationStatus(field.prefix) }}</span>
                  </label>
                  <div v-else class="mt-3 grid grid-cols-1 gap-1 text-[11px] leading-5 text-slate-500 sm:grid-cols-3 sm:gap-x-3">
                    <span>确认时间：{{ formatDateTime(selectedRow?.[`${field.prefix}ConfirmedAt`]) }}</span>
                    <span>有效期至：{{ confirmationExpiresText(selectedRow, field.prefix) }}</span>
                    <span>确认人：{{ selectedRow?.[`${field.prefix}ConfirmedBy`] || '-' }}</span>
                  </div>
                  <p v-if="isEditing" class="mt-2 text-[11px] leading-5 text-slate-400">勾选后保存即开始计算 6 个月有效期；取消勾选并保存后立即取消确认。</p>
                </div>
              </div>
            </section>

            <section v-if="drawerMode !== 'create'" class="mt-4 rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
                <div class="flex min-w-0 items-center gap-2">
                  <span class="h-4 w-1 rounded-full bg-blue-600"></span>
                  <Boxes class="h-4 w-4 text-blue-600" />
                  <h3 class="text-sm font-bold text-slate-900">关联产品</h3>
                  <span class="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-bold text-slate-500">{{ relatedProducts.length }} 项</span>
                </div>
                <span v-if="detailLoading" class="inline-flex items-center gap-1.5 text-xs font-semibold text-blue-600">
                  <LoaderCircle class="h-3.5 w-3.5 animate-spin" />加载中
                </span>
              </div>

              <div v-if="detailLoading && !relatedProducts.length" class="py-10 text-center text-sm font-medium text-slate-400">
                正在加载关联产品...
              </div>
              <div v-else-if="!relatedProducts.length" class="py-10 text-center text-sm font-medium text-slate-400">
                暂无关联产品
              </div>
              <div v-else class="grid grid-cols-1 gap-4 xl:grid-cols-2">
                <div class="rounded-md border border-slate-100 bg-slate-50/70 px-3 py-3">
                  <div class="mb-2 flex items-center justify-between gap-2">
                    <div class="inline-flex items-center gap-2 text-xs font-semibold text-slate-500">
                      <span class="h-2 w-2 rounded-full bg-emerald-500"></span>
                      新增件
                    </div>
                    <span class="text-xs font-semibold text-slate-400">{{ initialRelatedProducts.length }} 项</span>
                  </div>
                  <div class="flex min-h-10 flex-wrap gap-2">
                    <button
                      v-for="product in initialRelatedProducts"
                      :key="`${product.productId || product.id}-initial-related-product`"
                      type="button"
                      class="inline-flex min-h-8 max-w-full items-center gap-1.5 rounded-full border px-2 py-1 text-xs font-semibold transition-colors hover:shadow-sm"
                      :class="relatedProductBubbleClass(product)"
                      :title="[relatedProductName(product), product.model, relatedProductCategory(product), relatedProductCode(product)].filter(Boolean).join(' · ')"
                      @click="openRelatedProduct(product)"
                    >
                      <span class="max-w-[180px] truncate">{{ relatedProductName(product) }}</span>
                      <span class="max-w-[180px] truncate opacity-80">{{ product.model || '-' }}</span>
                      <span class="shrink-0 rounded-full bg-white/80 px-1.5 py-0.5 font-mono text-[10px] leading-none text-blue-700">{{ relatedProductCode(product) }}</span>
                    </button>
                    <span v-if="!initialRelatedProducts.length" class="text-sm font-medium text-slate-400">暂无新增件</span>
                  </div>
                </div>

                <div class="rounded-md border border-slate-100 bg-slate-50/70 px-3 py-3">
                  <div class="mb-2 flex items-center justify-between gap-2">
                    <div class="inline-flex items-center gap-2 text-xs font-semibold text-slate-500">
                      <span class="h-2 w-2 rounded-full bg-amber-500"></span>
                      借用件
                    </div>
                    <span class="text-xs font-semibold text-slate-400">{{ borrowedRelatedProducts.length }} 项</span>
                  </div>
                  <div class="flex max-h-[156px] min-h-10 flex-wrap gap-2 overflow-auto pr-1" style="scrollbar-width:thin">
                    <button
                      v-for="product in borrowedRelatedProducts"
                      :key="`${product.productId || product.id}-borrowed-related-product`"
                      type="button"
                      class="inline-flex min-h-8 max-w-full items-center gap-1.5 rounded-full border px-2 py-1 text-xs font-semibold transition-colors hover:shadow-sm"
                      :class="relatedProductBubbleClass(product)"
                      :title="[relatedProductName(product), product.model, relatedProductCategory(product), relatedProductCode(product)].filter(Boolean).join(' · ')"
                      @click="openRelatedProduct(product)"
                    >
                      <span class="max-w-[180px] truncate">{{ relatedProductName(product) }}</span>
                      <span class="max-w-[180px] truncate opacity-80">{{ product.model || '-' }}</span>
                      <span class="shrink-0 rounded-full bg-white/80 px-1.5 py-0.5 font-mono text-[10px] leading-none text-blue-700">{{ relatedProductCode(product) }}</span>
                    </button>
                    <span v-if="!borrowedRelatedProducts.length" class="text-sm font-medium text-slate-400">暂无借用件</span>
                  </div>
                </div>
              </div>
            </section>
          </div>

          <footer class="flex shrink-0 items-center justify-center gap-3 border-t border-slate-200 bg-white px-5 py-3">
            <template v-if="isEditing">
              <button type="button" class="inline-flex h-9 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-4 text-sm font-semibold text-slate-600 hover:bg-slate-50" :disabled="saving" @click="cancelEdit"><X class="h-4 w-4" />取消</button>
              <button type="button" class="inline-flex h-9 items-center gap-1.5 rounded-md bg-blue-600 px-4 text-sm font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60" :disabled="saveDisabled" @click="saveMaterial">
                <LoaderCircle v-if="saving" class="h-4 w-4 animate-spin" /><Save v-else class="h-4 w-4" />{{ saving ? '保存中...' : '保存' }}
              </button>
            </template>
            <template v-else-if="recycleMode">
              <button v-if="canManage" type="button" class="inline-flex h-9 items-center gap-1.5 rounded-md bg-blue-600 px-4 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60" :disabled="restoring" @click="restoreMaterial"><LoaderCircle v-if="restoring" class="h-4 w-4 animate-spin" /><Undo2 v-else class="h-4 w-4" />{{ restoring ? '恢复中...' : '恢复' }}</button>
            </template>
            <template v-else-if="canManage">
              <button type="button" class="inline-flex h-9 items-center gap-1.5 rounded-md border border-red-200 bg-white px-4 text-sm font-semibold text-red-600 hover:bg-red-50 disabled:opacity-60" :disabled="deleting" @click="requestDeleteMaterial"><Trash2 class="h-4 w-4" />删除</button>
              <button type="button" class="inline-flex h-9 items-center gap-1.5 rounded-md bg-blue-600 px-4 text-sm font-semibold text-white hover:bg-blue-700" @click="startEdit"><Pencil class="h-4 w-4" />编辑</button>
            </template>
          </footer>
        </aside>
      </div>
    </Teleport>
</template>

<style>
.base-bom-list-table thead tr:first-child th {
  background: linear-gradient(180deg, #f8fafc 0%, #eef3f8 100%);
  color: #1f2937;
  font-size: 13px;
  font-weight: 800;
  line-height: 1.25;
  padding-top: 6px;
  padding-bottom: 6px;
}

.base-bom-list-table th,
.base-bom-list-table td {
  background-clip: padding-box;
}

.base-bom-list-table .customer-list-row {
  min-height: 48px;
}

.base-bom-list-table .customer-list-row > td {
  height: auto;
  max-height: none;
  border-right: 1px solid #edf3f8;
  border-bottom: 1px solid #dfe8f2;
  vertical-align: middle;
}

.base-bom-list-table .base-bom-sequence-cell,
.base-bom-list-table .base-bom-material-cell {
  position: sticky;
  background: #fff !important;
}

.base-bom-list-table .base-bom-sequence-cell {
  left: 0;
  z-index: 30;
}

.base-bom-list-table .base-bom-material-cell {
  left: 48px;
  z-index: 20;
  padding: 0;
  box-shadow: 4px 0 12px -4px rgba(0, 0, 0, 0.05);
}

.base-bom-list-table .base-bom-material-copy {
  display: flex;
  min-height: 47px;
  min-width: 0;
  flex-direction: column;
  justify-content: center;
  padding: 6px 10px;
}

.base-bom-list-table .base-bom-material-name,
.base-bom-list-table .base-bom-material-spec {
  display: -webkit-box;
  overflow: hidden;
  white-space: normal;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  text-overflow: ellipsis;
}

.base-bom-list-table .base-bom-material-name {
  max-height: 36px;
  line-height: 18px;
  -webkit-line-clamp: 2;
}

.base-bom-list-table .base-bom-material-spec {
  max-height: 28px;
  line-height: 14px;
  -webkit-line-clamp: 2;
}

.base-bom-list-table .customer-list-row:nth-child(odd) > td {
  background-color: #ffffff !important;
}

.base-bom-list-table .customer-list-row:nth-child(even) > td {
  background-color: #f8fbff !important;
}

.base-bom-list-table .customer-list-row:nth-child(even) > td.base-bom-sequence-cell,
.base-bom-list-table .customer-list-row:nth-child(even) > td.base-bom-material-cell {
  background-color: #f8fbff !important;
}

.base-bom-list-table .customer-list-row:hover > td {
  background-color: #edf6ff !important;
}

.base-bom-list-table .customer-list-row:hover > td.base-bom-sequence-cell,
.base-bom-list-table .customer-list-row:hover > td.base-bom-material-cell {
  background-color: #edf6ff !important;
}

.base-bom-list-table .customer-list-row.is-selected > td {
  background-color: #e8f1ff !important;
  border-bottom-color: #bfd7ff;
  box-shadow: inset 0 1px 0 rgba(59, 130, 246, 0.1), inset 0 -1px 0 rgba(59, 130, 246, 0.14);
}

.base-bom-list-table .customer-list-row.is-selected > td.base-bom-sequence-cell,
.base-bom-list-table .customer-list-row.is-selected > td.base-bom-material-cell {
  background-color: #e8f1ff !important;
}

.base-bom-combo-table-row {
  background-color: #ffffff;
}

.base-bom-combo-table-row:nth-child(even) {
  background-color: #f8fbff;
}

.base-bom-combo-table-row:hover {
  background-color: #edf6ff;
}

.base-bom-combo-table-row.is-discarded > * {
  color: #94a3b8 !important;
  opacity: 0.5;
  text-decoration: line-through;
}

.base-bom-combo-table-row.is-discarded > *:last-child {
  opacity: 0.72;
}

.base-bom-combo-table-row > * {
  min-height: 44px;
}

.base-bom-combo-grid-table {
  border-top: 1px solid #e2e8f0;
  border-left: 1px solid #e2e8f0;
}

.base-bom-combo-grid-table th,
.base-bom-combo-grid-table td {
  border-right: 1px solid #e5edf6;
  border-bottom: 1px solid #e5edf6;
  background-clip: padding-box;
  vertical-align: middle;
}

.base-bom-combo-grid-table thead th {
  height: 36px;
  background: linear-gradient(180deg, #f8fafc 0%, #eef3f8 100%);
  color: #1f2937;
  font-size: 13px;
  font-weight: 800;
  line-height: 1.25;
  letter-spacing: 0;
}

.base-bom-combo-grid-table thead th.combo-sequence-head {
  position: sticky;
  left: 0;
  z-index: 130;
  background: linear-gradient(180deg, #edf3f9 0%, #e4ebf3 100%);
}

.base-bom-combo-grid-table thead th.combo-material-head {
  position: sticky;
  left: 52px;
  z-index: 120;
  background: linear-gradient(180deg, #edf3f9 0%, #e4ebf3 100%);
  box-shadow: 1px 0 0 #cbd5e1;
}

.base-bom-combo-grid-table tbody tr > td.combo-sequence-cell {
  position: sticky;
  left: 0;
  z-index: 30;
  background: #fff;
}

.base-bom-combo-grid-table tbody tr > td.combo-material-cell {
  position: sticky;
  left: 52px;
  z-index: 20;
  background: #fff;
  box-shadow: 1px 0 0 #dbe3ec;
}

.base-bom-combo-grid-table tbody tr:nth-child(even) > td {
  background-color: #fbfdff;
}

.base-bom-combo-grid-table tbody tr:nth-child(even) > td.combo-sequence-cell,
.base-bom-combo-grid-table tbody tr:nth-child(even) > td.combo-material-cell {
  background-color: #fbfdff;
}

.base-bom-combo-grid-table tbody tr:hover > td {
  background-color: #eff6ff;
}

.base-bom-combo-grid-table tbody tr:hover > td.combo-sequence-cell,
.base-bom-combo-grid-table tbody tr:hover > td.combo-material-cell {
  background-color: #eff6ff;
}

.base-bom-combo-grid-table .combo-material-copy {
  min-width: 0;
  min-height: 47px;
  display: flex;
  flex-direction: column;
  justify-content: center;
}

.base-bom-combo-product-sidebar {
  scrollbar-width: none;
}

.base-bom-combo-product-filter-grid .product-archive-filter-trigger {
  height: 36px;
  border-radius: 6px;
  padding-right: 8px;
  padding-left: 8px;
  font-size: 12px;
}

.base-bom-combo-product-filter-grid .product-archive-filter-trigger.pr-7 {
  padding-right: 28px;
}

.base-bom-combo-product-filter-grid .product-archive-filter-menu {
  margin-top: 1px;
}

.base-bom-combo-product-list {
  scrollbar-width: none;
}

.base-bom-combo-product-list::-webkit-scrollbar {
  display: none;
}

.base-bom-combo-product-row.is-selected {
  border-color: #93c5fd;
  background-color: #eff6ff;
  color: #1d4ed8;
  box-shadow: inset 4px 0 0 #2563eb;
}

.base-bom-combo-product-meta {
  color: #94a3b8;
}
</style>
