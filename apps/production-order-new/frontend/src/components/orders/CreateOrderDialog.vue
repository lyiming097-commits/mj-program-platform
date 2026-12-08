<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { Calculator, Check, ChevronDown, ClipboardList, Download, FileText, Loader2, Paperclip, Pencil, Plus, RefreshCcw, Search, Trash2, X } from "@lucide/vue";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";

import { productionOrderApi } from "@/api/productionOrderApi";
import { loadBusinessSettings, useBusinessSettings } from "@/composables/useBusinessSettings";
import { useDialogFocus } from "@/composables/useDialogFocus";
import {
  shouldBypassPageUnload,
  useUnsavedChangesGuard,
} from "@/composables/useUnsavedChangesGuard";
import { loadLoginSession } from "@/session";
import TableFilterMenu from "@/components/examples/TableFilterMenu.vue";
import ContractPreviewDialog from "@/components/contracts/ContractPreviewDialog.vue";
import ContractExportDialog from "@/components/contracts/ContractExportDialog.vue";
import CrmCustomerPicker from "@/components/orders/CrmCustomerPicker.vue";
import InternalProductCatalogDialog from "@/components/orders/InternalProductCatalogDialog.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import AttachmentUploadField from "@/components/ui/AttachmentUploadField.vue";
import ModalDialog from "@/components/ui/ModalDialog.vue";
import OrderFormSelect from "@/components/ui/OrderFormSelect.vue";
import {
  CONTRACT_FEE_NAMES,
  budgetDetailFromCalculation,
  calculateContractFee,
  feeMode,
  normalizedFeeDefaults,
} from "@/utils/contractFeeCalculations";

const emit = defineEmits(["close", "created"]);
const createOrderDialogRef = ref(null);
const { handleKeydown: handleCreateOrderDialogKeydown } = useDialogFocus(createOrderDialogRef, {
  initialSelector: "[data-order-source-tab='sales']",
  onEscape: requestCreateClose,
  lockScroll: true,
});
const busy = ref(false);
const submitPending = ref(false);
const error = ref("");
const errorAlertRef = ref(null);
const validationFocusRequest = ref(null);
const draftTouched = ref(false);
const draftTrackingReady = ref(false);
const discardDraftOpen = ref(false);
const orderSource = ref("manual");
const bindCrmOpportunity = ref(false);
const isInternalOrder = computed(() => orderSource.value === "internal");
const orderCategory = computed(() => (isInternalOrder.value ? "internal" : "sales"));
const internalAttributes = ref([]);
const internalEmployees = ref([]);
const internalResourcesLoading = ref(false);
const internalResourcesError = ref("");
const internalResourcesLoaded = ref(false);
const internalResourceRequestSequence = ref(0);
const crmProjectQuery = ref("");
const crmProjects = ref([]);
const crmProjectLoading = ref(false);
const crmProjectHasNext = ref(false);
const crmProjectPage = ref(0);
const crmProjectRequestSequence = ref(0);
const crmProductLoading = ref(false);
const selectedCrmProjectId = ref("");
const selectedCrmProject = ref(null);
const selectedCrmCustomer = ref(null);
const crmCustomerDetailLoading = ref(false);
const crmCustomerDetailRequestSequence = ref(0);
const customerBusinessInfoEditing = ref(false);
const customerBusinessInfoSaving = ref(false);
const customerBusinessInfoError = ref("");
const customerBusinessInfoContextLocked = computed(() => (
  customerBusinessInfoEditing.value || customerBusinessInfoSaving.value
));
const crmLockConfirmAction = ref("");
const crmLockPending = ref(false);
const crmLockError = ref("");
const createOperationPending = computed(() => (
  busy.value || submitPending.value || customerBusinessInfoSaving.value || crmLockPending.value
));
useUnsavedChangesGuard(
  () => draftTouched.value || createOperationPending.value,
  { message: "当前订单草稿尚未保存，离开后本次录入不会保留。" },
);
// Keep track of values that were copied from the selected CRM customer.  When
// the customer changes, only untouched auto-filled fields are refreshed; an
// explicit address/contact edit remains the user's source of truth.
const crmCustomerAutofill = reactive({ address: "", consignee: "", phone: "" });
const crmProjectPickerOpen = ref(false);
const crmProjectPickerRoot = ref(null);
const crmProjectInputRef = ref(null);
const crmProjectOptionsStyle = ref({});
const crmHighlightedIndex = ref(0);
const crmProducts = ref([]);
const crmContracts = ref([]);
const crmContractLoading = ref(false);
const selectedCrmContractId = ref("");
const crmCompanyEntities = ref([]);
const crmCompanyEntitiesLoading = ref(false);
const crmCompanyEntitiesLoaded = ref(false);
const crmCompanyEntitiesLoadError = ref("");
const crmSigningUnitMatchError = ref("");
const selectedCrmCompanyEntityId = ref("");
const crmCompanyEntityRequestSequence = ref(0);
const crmError = ref("");
const crmOpportunityControl = ref(null);
const crmOpportunityLockEnabled = computed(() => crmOpportunityControl.value?.lockEnabled === true);
const crmOverOrderConfirmOpen = ref(false);
const crmOverOrderItems = ref([]);
const crmPendingPayload = ref(null);
// Product code search is scoped to one manual-order row. The popover is
// teleported to body so it remains usable inside the wide, scrollable table.
const productCodePickerRow = ref(null);
const productCodePickerMode = ref("external");
const productCodePickerOpen = ref(false);
const productCodeQuery = ref("");
const productCodeItems = ref([]);
const productCodeLoading = ref(false);
const productCodeHasNext = ref(false);
const productCodePage = ref(0);
const productCodeTotal = ref(0);
const productCodeRequestSequence = ref(0);
const productCodeAnchor = ref(null);
const productCodePicker = ref(null);
const productCodeOptionsStyle = ref({});
const productCodeHighlightedIndex = ref(0);
const productCatalogOpen = ref(false);
const productCatalogTarget = ref("internal");
let productCodeSearchTimer;
let productCodeLoadedQuery = null;
let crmProjectSearchTimer;
const crmProductTableDrag = {
  element: null,
  pointerId: null,
  startX: 0,
  scrollLeft: 0,
};
const productDropdownOptions = {
  makeBuy: [
    { value: "自制", label: "自制" },
    { value: "外购", label: "外购" },
  ],
  customized: [
    { value: "yes", label: "是" },
    { value: "no", label: "否" },
  ],
};
const contractTypeOptions = [
  { value: "standard", label: "标准合同" },
  { value: "nonstandard", label: "非标合同" },
];

// External contract fields follow the same seven-stage structure used by the
// CRM contract workspace.  All stages start open so a new order can be entered
// in one pass; operators can still collapse any stage while editing.
const contractStageDefinitions = [
  { id: "type", number: 1, title: "合同类型和签约单位" },
  { id: "basic", number: 2, title: "合同基础信息" },
  { id: "products", number: 3, title: "产品明细" },
  { id: "fees", number: 4, title: "订单辅助费用" },
  { id: "payment", number: 5, title: "付款方式" },
  { id: "delivery", number: 6, title: "发货信息" },
  { id: "clauses", number: 7, title: "格式条款与归档" },
];
const clauseFields = [
  { key: "quality", label: "质量与技术标准" },
  { key: "invoice", label: "发票开具" },
  { key: "custodySignoff", label: "保管权交接与签收" },
  { key: "ownershipTransfer", label: "货物物权交接" },
  { key: "breach", label: "违约责任" },
  { key: "forceMajeure", label: "不可抗力声明" },
  { key: "dispute", label: "纠纷解决方式" },
  { key: "other", label: "其他约定" },
];
const customerBusinessFields = [
  { key: "fullName", label: "客户全称", ai: "crm-customer-business-full-name" },
  { key: "taxNumber", label: "税号", ai: "crm-customer-business-tax-number" },
  { key: "bankName", label: "开户行", ai: "crm-customer-business-bank-name" },
  { key: "bankAccount", label: "账号", ai: "crm-customer-business-bank-account" },
  { key: "businessAddress", label: "地址", ai: "crm-customer-business-address", multiline: true },
  { key: "businessPhone", label: "电话", ai: "crm-customer-business-phone" },
];

function emptyCustomerBusinessInfo() {
  return Object.fromEntries(customerBusinessFields.map((field) => [field.key, ""]));
}

const customerBusinessInfoDraft = reactive(emptyCustomerBusinessInfo());
const externalStageOpen = reactive({
  type: true,
  basic: true,
  products: true,
  fees: true,
  payment: true,
  delivery: true,
  clauses: true,
});
const previewOpen = ref(false);
const previewRef = ref(null);
const exportOpen = ref(false);
const loginSession = loadLoginSession() || {};
const currentApplicantId = String(loginSession.actorUserId || loginSession.userId || "").trim();
const currentApplicantName = String(
  loginSession.actorName
  || loginSession.name
  || loginSession.nick
  || currentApplicantId,
).trim();
const { values: businessSettingValues } = useBusinessSettings();
const contractFeeBudgetDefaults = computed(() => normalizedFeeDefaults(businessSettingValues.value?.contract_fee_budget_defaults));
const productLibraryServiceDefaults = computed(() => (
  businessSettingValues.value?.product_library_service_defaults
  && typeof businessSettingValues.value.product_library_service_defaults === "object"
    ? businessSettingValues.value.product_library_service_defaults
    : {}
));
const feeBudgetTarget = ref(null);
const feeBudgetDraft = reactive({
  distance: "",
  kmPrice: "",
  unitPrice: "",
  travelFee: "",
  manualAmount: "",
  temp: {},
});

function todayIso() {
  return new Date().toISOString().slice(0, 10);
}

function markDraftTouched(event) {
  if (event?.target?.id === "create-order-crm-opportunity") return;
  draftTouched.value = true;
}

function handleCreateOrderKeydown(event) {
  if (event.key === "Escape") {
    const target = event.target;
    const crmProjectOpen = crmProjectPickerOpen.value && target?.closest?.(".crm-project-combobox");
    if (crmProjectOpen) {
      event.preventDefault();
      event.stopPropagation();
      closeCrmProjectPicker({ restoreFocus: true });
      return;
    }
    const compositeRoot = target?.closest?.(".crm-customer-picker, .order-form-select, .example-filter");
    const compositeOpen = compositeRoot?.classList.contains("open")
      || Boolean(compositeRoot?.querySelector?.("[aria-expanded='true']"))
      || target?.matches?.("[role='combobox'][aria-expanded='true'], input[aria-controls][aria-expanded='true']");
    // The child control handles the same event after this capture listener.
    if (compositeOpen) {
      event.preventDefault();
      return;
    }
  }
  handleCreateOrderDialogKeydown(event);
}

function stageValidationMessage(stageId) {
  return error.value && validationFocusRequest.value?.stageId === stageId ? error.value : "";
}

function stageHasValidationError(stageId) {
  return Boolean(stageValidationMessage(stageId));
}

function requestCreateClose() {
  if (createOperationPending.value) return;
  if (draftTouched.value) {
    discardDraftOpen.value = true;
    return;
  }
  emit("close");
}

function continueEditingDraft() {
  discardDraftOpen.value = false;
}

function confirmDiscardDraft() {
  if (createOperationPending.value) return;
  discardDraftOpen.value = false;
  draftTouched.value = false;
  emit("close");
}

function handleBeforeUnload(event) {
  if (shouldBypassPageUnload()) return;
  if (!draftTouched.value && !createOperationPending.value) return;
  event.preventDefault();
  event.returnValue = "";
}

function settingList(key, fallback = []) {
  const value = businessSettingValues.value?.[key];
  return Array.isArray(value) && value.length ? value.map((item) => String(item || "").trim()).filter(Boolean) : fallback;
}

function crmCompanyEntityId(entity) {
  return String(entity?.id || entity?.entityId || "").trim();
}

function normalizeCrmCompanyEntity(entity) {
  if (!entity || typeof entity !== "object") return null;
  const id = crmCompanyEntityId(entity);
  const companyName = String(entity.companyName || "").trim();
  if (!id || !companyName) return null;
  return {
    ...entity,
    id,
    companyName,
    category: String(entity.category || "").trim(),
    taxNumber: String(entity.taxNumber || "").trim(),
    bankName: String(entity.bankName || "").trim(),
    bankAccount: String(entity.bankAccount || "").trim(),
    address: String(entity.address || "").trim(),
    phone: String(entity.phone || "").trim(),
  };
}

function findCrmCompanyEntity(value) {
  const normalized = String(value || "").trim();
  if (!normalized) return null;
  return crmCompanyEntities.value.find((entity) => (
    entity.id === normalized
    || entity.companyName === normalized
    || (entity.category && entity.category === normalized)
  )) || null;
}

const crmSigningUnitOptions = computed(() => crmCompanyEntities.value.map((entity) => ({
  value: entity.id,
  label: entity.companyName,
})));
const signingUnitOptions = computed(() => crmSigningUnitOptions.value);
const signingUnitSelectValue = computed({
  get: () => selectedCrmCompanyEntityId.value,
  set: (value) => {
    const entity = findCrmCompanyEntity(value);
    selectedCrmCompanyEntityId.value = entity?.id || "";
    form.signingUnit = entity?.companyName || "";
    crmSigningUnitMatchError.value = "";
  },
});
const crmSigningUnitError = computed(() => (
  crmCompanyEntitiesLoadError.value || crmSigningUnitMatchError.value
));

function signingUnitProfile(unit) {
  const label = String(unit || "").trim();
  const entity = findCrmCompanyEntity(selectedCrmCompanyEntityId.value || label);
  if (entity) {
    const fullName = String(entity?.companyName || label).trim();
    const bank = String(entity?.bankName || "").trim();
    const account = String(entity?.bankAccount || "").trim();
    return {
      source: "crm",
      category: String(entity?.category || "").trim(),
      fullName,
      title: "销售合同",
      taxNo: String(entity?.taxNumber || "").trim(),
      bank,
      account,
      bankLine: [fullName ? `账户名：${fullName}` : "", bank ? `开户行：${bank}` : "", account ? `账号：${account}` : ""].filter(Boolean).join("；"),
      deliveryLeadTime: "",
      productMode: "standard",
      crmCompanyEntityId: entity?.id || "",
      address: String(entity?.address || "").trim(),
      phone: String(entity?.phone || "").trim(),
      snapshotAt: new Date().toISOString(),
    };
  }
  return {
    fullName: label,
    title: "销售合同",
    taxNo: "",
    bank: "",
    account: "",
    bankLine: "",
    deliveryLeadTime: "",
    productMode: "standard",
  };
}

function crmSigningCompanyFromContract(contract) {
  return String(contract?.sellerName || contract?.signingCompany || contract?.signingUnit || "").trim();
}

function crmSigningCompanyFromProject(project) {
  return String(project?.signingCompany || project?.signing_company || "").trim();
}

function applyCrmSigningCompany(value, { fallbackToFirst = false, sourceLabel = "CRM" } = {}) {
  if (isInternalOrder.value || form.contractType === "nonstandard") return null;
  const requested = String(value || "").trim();
  const entity = findCrmCompanyEntity(requested)
    || (fallbackToFirst && !requested ? crmCompanyEntities.value[0] : null);
  if (entity) {
    selectedCrmCompanyEntityId.value = entity.id;
    form.signingUnit = entity.companyName;
    crmSigningUnitMatchError.value = "";
    return entity;
  }
  selectedCrmCompanyEntityId.value = "";
  form.signingUnit = "";
  if (requested) {
    crmSigningUnitMatchError.value = `${sourceLabel}中的我司主体“${requested}”不在 CRM 我司主体目录中，请重新选择`;
  } else if (crmCompanyEntitiesLoaded.value && !crmCompanyEntities.value.length) {
    crmSigningUnitMatchError.value = "CRM 中还没有可选的我司主体";
  } else {
    crmSigningUnitMatchError.value = "";
  }
  return null;
}

function preferredCrmSigningCompany() {
  return String(selectedCrmCompanyEntityId.value || "").trim()
    || crmSigningCompanyFromContract(selectedCrmContract.value)
    || crmSigningCompanyFromProject(selectedCrmProject.value)
    || String(form.signingUnit || "").trim();
}

async function loadCrmCompanyEntities({ force = false } = {}) {
  if (crmCompanyEntitiesLoading.value) return;
  if (crmCompanyEntitiesLoaded.value && !force) {
    if (!isInternalOrder.value) {
      applyCrmSigningCompany(preferredCrmSigningCompany(), { fallbackToFirst: true });
    }
    return;
  }
  const sequence = crmCompanyEntityRequestSequence.value + 1;
  crmCompanyEntityRequestSequence.value = sequence;
  crmCompanyEntitiesLoading.value = true;
  crmCompanyEntitiesLoadError.value = "";
  try {
    const response = await productionOrderApi.crmCompanyEntities();
    if (sequence !== crmCompanyEntityRequestSequence.value) return;
    const seen = new Set();
    crmCompanyEntities.value = (Array.isArray(response?.items) ? response.items : [])
      .map(normalizeCrmCompanyEntity)
      .filter((entity) => {
        if (!entity || seen.has(entity.companyName)) return false;
        seen.add(entity.companyName);
        return true;
      });
    crmCompanyEntitiesLoaded.value = true;
    if (!isInternalOrder.value) {
      applyCrmSigningCompany(preferredCrmSigningCompany(), { fallbackToFirst: true });
    }
  } catch (reason) {
    if (sequence !== crmCompanyEntityRequestSequence.value) return;
    crmCompanyEntities.value = [];
    crmCompanyEntitiesLoaded.value = false;
    selectedCrmCompanyEntityId.value = "";
    form.signingUnit = "";
    crmCompanyEntitiesLoadError.value = reason instanceof Error ? reason.message : "CRM 我司主体读取失败";
  } finally {
    if (sequence === crmCompanyEntityRequestSequence.value) crmCompanyEntitiesLoading.value = false;
  }
}

const orderPaymentTerms = computed(() => settingList("payment_terms", ["30%预付款，70%到货验收后", "款到发货", "月结30天", "按合同节点付款"]));
const contractFeeOwners = computed(() => settingList("contract_fee_owners", ["客户承担", "我方承担", "费用暂不确定"]));
const contractProductTypes = computed(() => settingList("contract_product_types", ["标准产品", "定制产品"]));
const contractProductTypeOptions = computed(() => contractProductTypes.value.map((label) => {
  const text = String(label || "").trim();
  const normalized = text.toLowerCase();
  const value = normalized === "custom" || text.includes("定制") ? "custom" : "standard";
  return { value, label: text || (value === "custom" ? "定制产品" : "标准产品") };
}));
const logisticsModes = computed(() => settingList("logistics_modes", ["物流发货", "专车送达", "快递寄送", "业务员带货", "客户自提"]));
const unloadRequirements = computed(() => settingList("unload_requirements", ["无需卸货", "需要卸货，费用客户承担", "需要卸货，费用供方承担"]));
const upstairsRequirements = computed(() => settingList("upstairs_requirements", ["无需上楼", "需要上楼，费用客户承担", "需要上楼，费用供方承担"]));
const installationRequirements = computed(() => settingList("installation_requirements", ["无需安装", "需要安装，费用客户承担", "需要安装，费用供方承担"]));
const shippingFeeOwners = computed(() => settingList("shipping_fee_owners", ["客户承担", "供方承担"]));
const standardContractClauses = computed(() => {
  const clauses = businessSettingValues.value?.contract_template?.clauses;
  return clauses && typeof clauses === "object" ? clauses : {};
});

function emptyContractFee(name = "") {
  return {
    _draftKey: `contract-fee-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    name,
    owner: contractFeeOwners.value[0] || "客户承担",
    amount: "",
    // This marker exists only while a new draft is open.  It is removed from
    // the API payload so a persisted contract remains an immutable snapshot.
    budgetDetail: { formulaDetail: "", autoCalculated: true },
    note: "",
  };
}

function defaultContractFees() {
  return CONTRACT_FEE_NAMES.map((name) => emptyContractFee(name));
}
function emptyManualProduct() {
  return {
    productNo: "",
    productId: "",
    productCode: "",
    makeBuy: "",
    name: "",
    specification: "",
    unit: "",
    quantity: "",
    dueDate: "",
    customized: "",
    shippingMethod: "",
    labelContent: "",
    brandModel: "",
    customContent: "",
    customFilesText: "",
    unitPrice: "",
    costPrice: "",
    taxRate: 13,
    standardLeadDays: 0,
    remark: "",
    productType: "",
    requirement: "",
    customRequirements: {},
  };
}

function emptyInternalProduct() {
  return {
    productId: "",
    productCode: "",
    name: "",
    specification: "",
    unit: "",
    factoryPrice: "",
    quantity: "",
    costPrice: "",
    dueDate: "",
    processHours: {},
    customRequirements: {},
  };
}

const form = reactive({
  totalAmount: 0,
  customerName: "",
  contract: "",
  contractNo: "",
  contractType: "standard",
  signingUnit: "",
  proposedSignDate: "",
  customerContact: "",
  customerPhone: "",
  customerAddress: "",
  orderDate: "",
  projectName: "",
  sales: "",
  createdBy: "",
  orderType: "",
  warrantyPeriod: "",
  packagingMethod: "",
  customerBusinessInfo: emptyCustomerBusinessInfo(),
  paymentTerms: "",
  paymentPercent: 30,
  paymentPlan: { mode: "standard", advancePercent: 30, manualTerm: "" },
  deliveryDate: "",
  deliveryInfo: {
    date: "",
    leadTimeText: "",
    address: "",
    consignee: "",
    phone: "",
    packageRequirement: "",
    transportRequirement: "",
    logisticsUnit: "",
    unload: "",
    upstairs: "",
    installation: "",
    feeOwner: "",
    feeAmount: "",
    feeUnknown: false,
    unloadFeeAmount: "",
    unloadFeeUnknown: false,
    upstairsFeeAmount: "",
    upstairsFeeUnknown: false,
    installationFeeAmount: "",
    installationFeeUnknown: false,
  },
  fees: [],
  clauses: {},
  internalData: { grossProfit: "", grossMargin: "", reviewNote: "", supplierPayment: "" },
  contractAttachmentsText: "",
  orderAttachmentsText: "",
  products: [],
});

const feeBudgetCalculation = computed(() => {
  if (!feeBudgetTarget.value) return null;
  return feeBudgetCalculationFor(feeBudgetTarget.value, feeBudgetDraft);
});
const feeBudgetMode = computed(() => feeMode(feeBudgetTarget.value?.name));
const feeBudgetRows = computed(() => feeBudgetCalculation.value?.rows || []);

const internalForm = reactive({
  projectName: "",
  internalAttribute: "",
  applicantId: currentApplicantId,
  applicant: currentApplicantName,
  note: "",
  products: [],
});

// Keep the unbound and CRM-bound sales drafts isolated while the drawer is
// open. Toggling opportunity binding should restore the matching partial draft
// instead of silently replacing customer, product, or contract input.
const externalSourceDrafts = reactive({
  manual: null,
  crm_project: null,
});

function cloneDraft(value) {
  try {
    return JSON.parse(JSON.stringify(value));
  } catch {
    return null;
  }
}

function saveExternalSourceDraft(source = orderSource.value) {
  if (!(source === "manual" || source === "crm_project")) return;
  externalSourceDrafts[source] = {
    form: cloneDraft(form),
    selectedCrmProjectId: String(selectedCrmProjectId.value || ""),
    selectedCrmProject: cloneDraft(selectedCrmProject.value),
    selectedCrmCustomer: cloneDraft(selectedCrmCustomer.value),
    customerBusinessInfoDraft: cloneDraft(customerBusinessInfoDraft),
    customerBusinessInfoEditing: customerBusinessInfoEditing.value,
    crmCustomerAutofill: cloneDraft(crmCustomerAutofill),
    crmProducts: cloneDraft(crmProducts.value) || [],
    crmContracts: cloneDraft(crmContracts.value) || [],
    selectedCrmContractId: String(selectedCrmContractId.value || ""),
    selectedCrmCompanyEntityId: String(selectedCrmCompanyEntityId.value || ""),
    crmSigningUnitMatchError: String(crmSigningUnitMatchError.value || ""),
    crmOpportunityControl: cloneDraft(crmOpportunityControl.value),
    crmProjectQuery: String(crmProjectQuery.value || ""),
    externalStageOpen: cloneDraft(externalStageOpen),
  };
}

function restoreExternalSourceDraft(source) {
  if (!(source === "manual" || source === "crm_project")) return false;
  const draft = externalSourceDrafts[source];
  const nextForm = cloneDraft(draft?.form);
  if (!nextForm || typeof nextForm !== "object") return false;

  Object.assign(form, nextForm);
  if (!Array.isArray(form.products)) form.products = [];
  if (!form.customerBusinessInfo || typeof form.customerBusinessInfo !== "object") form.customerBusinessInfo = emptyCustomerBusinessInfo();
  selectedCrmProjectId.value = String(draft.selectedCrmProjectId || "");
  selectedCrmProject.value = cloneDraft(draft.selectedCrmProject);
  selectedCrmCustomer.value = cloneDraft(draft.selectedCrmCustomer);
  Object.assign(
    customerBusinessInfoDraft,
    emptyCustomerBusinessInfo(),
    cloneDraft(draft.customerBusinessInfoDraft) || cloneDraft(form.customerBusinessInfo),
  );
  customerBusinessInfoEditing.value = Boolean(draft.customerBusinessInfoEditing && selectedCrmCustomer.value?.canEdit === true);
  customerBusinessInfoError.value = "";
  Object.assign(crmCustomerAutofill, {
    address: "",
    consignee: "",
    phone: "",
    ...(draft.crmCustomerAutofill && typeof draft.crmCustomerAutofill === "object" ? draft.crmCustomerAutofill : {}),
  });
  crmProducts.value = Array.isArray(draft.crmProducts) ? cloneDraft(draft.crmProducts) : [];
  crmContracts.value = Array.isArray(draft.crmContracts) ? cloneDraft(draft.crmContracts) : [];
  selectedCrmContractId.value = String(draft.selectedCrmContractId || "");
  selectedCrmCompanyEntityId.value = String(draft.selectedCrmCompanyEntityId || "");
  crmSigningUnitMatchError.value = String(draft.crmSigningUnitMatchError || "");
  crmOpportunityControl.value = cloneDraft(draft.crmOpportunityControl);
  crmProjectQuery.value = String(draft.crmProjectQuery || "");
  Object.assign(externalStageOpen, {
    type: true,
    basic: true,
    products: true,
    fees: true,
    payment: true,
    delivery: true,
    clauses: true,
    ...(draft.externalStageOpen && typeof draft.externalStageOpen === "object" ? draft.externalStageOpen : {}),
  });
  initializeExternalContractDefaults();
  return true;
}

const internalAttributeOptions = computed(() => (
  Array.isArray(internalAttributes.value)
    ? internalAttributes.value.map((item) => String(item || "").trim()).filter(Boolean)
    : []
));

const internalEmployeeOptions = computed(() => internalEmployees.value.map((employee) => ({
  value: String(employee?.id || "").trim(),
  label: `${internalEmployeeName(employee)}${employee?.departments?.length ? ` · ${employee.departments.join(" / ")}` : ""}`,
})).filter((option) => option.value));

const selectedInternalApplicant = computed(() => (
  internalEmployees.value.find((item) => String(item?.id || "") === String(internalForm.applicantId || "")) || null
));

const internalTotals = computed(() => internalForm.products.reduce((summary, product) => {
  const quantity = Number(product?.quantity || 0);
  const factoryPrice = Number(product?.factoryPrice || 0);
  const costPrice = Number(product?.costPrice || 0);
  if (Number.isFinite(quantity) && Number.isFinite(factoryPrice)) summary.amount += quantity * factoryPrice;
  if (Number.isFinite(quantity) && Number.isFinite(costPrice)) summary.cost += quantity * costPrice;
  return summary;
}, { amount: 0, cost: 0 }));

const externalTotals = computed(() => form.products.reduce((summary, product) => {
  const quantity = Number(product?.quantity || 0);
  const salePrice = Number(product?.unitPrice || 0);
  const costPrice = Number(product?.costPrice || 0);
  if (Number.isFinite(quantity) && Number.isFinite(salePrice)) summary.amount += quantity * salePrice;
  if (Number.isFinite(quantity) && Number.isFinite(costPrice)) summary.cost += quantity * costPrice;
  return summary;
}, { amount: 0, cost: 0 }));

const externalFeeTotals = computed(() => form.fees.reduce((summary, fee) => {
  const amount = Number(fee?.amount);
  if (!Number.isFinite(amount) || amount < 0) return summary;
  if (fee.owner === "我方承担") summary.supplier += amount;
  else if (fee.owner === "客户承担") summary.customer += amount;
  return summary;
}, { customer: 0, supplier: 0 }));

function positiveLeadDays(value) {
  const days = Number(value);
  return Number.isFinite(days) && days > 0 ? Math.max(1, Math.round(days)) : 0;
}

function productStandardLeadDays(product = {}) {
  const configured = businessSettingValues.value?.standard_lead_days;
  const byProduct = configured?.byProduct && typeof configured.byProduct === "object" ? configured.byProduct : {};
  const explicitDays = positiveLeadDays(
    product.standardLeadDays
    || product.standard_lead_days
    || product.customRequirements?.catalogSnapshot?.standardLeadDays
    || product.customRequirements?.productCatalogProduct?.standardLeadDays,
  );
  if (explicitDays) return explicitDays;
  const productCodes = [product.productCode, product.kingdeeCode, product.productNo]
    .map((value) => String(value || "").trim())
    .filter(Boolean);
  const configuredDays = productCodes.map((code) => positiveLeadDays(byProduct[code])).find(Boolean);
  return configuredDays || positiveLeadDays(configured?.default) || 25;
}

const contractStandardLeadDays = computed(() => {
  const productDays = form.products.map(productStandardLeadDays).filter(Boolean);
  return productDays.length
    ? Math.max(...productDays)
    : positiveLeadDays(businessSettingValues.value?.standard_lead_days?.default) || 25;
});

const contractGrossProfit = computed(() => externalTotals.value.amount - externalTotals.value.cost - externalFeeTotals.value.supplier);
const contractGrossMargin = computed(() => externalTotals.value.amount > 0
  ? (contractGrossProfit.value / externalTotals.value.amount) * 100
  : 0);
const contractPaymentTermText = computed(() => paymentTermText());

function formatMoney(value) {
  const amount = Number(value || 0);
  return `¥${(Number.isFinite(amount) ? amount : 0).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function paymentTermText() {
  const plan = form.paymentPlan || {};
  const mode = String(plan.mode || "standard");
  if (mode === "manual") return String(plan.manualTerm || "").trim();
  const percent = Math.min(100, Math.max(0, Number(plan.advancePercent ?? form.paymentPercent ?? 30) || 0));
  const advance = externalTotals.value.amount * percent / 100;
  const balance = externalTotals.value.amount - advance;
  return `预付款${percent}%（${formatMoney(advance)}），发货前付清（${formatMoney(balance)}）`;
}

function toggleExternalStage(stageId) {
  if (!(stageId in externalStageOpen)) return;
  const nextOpen = !externalStageOpen[stageId];
  externalStageOpen[stageId] = nextOpen;
  if (stageId === "type" && !nextOpen) closeCrmProjectPicker();
}

function openExternalStage(stageId) {
  if (stageId in externalStageOpen) {
    externalStageOpen[stageId] = true;
  }
}

function stageComplete(stageId) {
  if (isInternalOrder.value) return false;
  if (stageId === "type") {
    const contractTypeComplete = Boolean(form.contractType && (form.contractType === "nonstandard" || form.signingUnit));
    const opportunityComplete = !bindCrmOpportunity.value || Boolean(selectedCrmProject.value);
    return contractTypeComplete && opportunityComplete;
  }
  if (stageId === "basic") return Boolean(
    crmCustomerId(selectedCrmCustomer.value)
    && String(form.proposedSignDate || "").trim()
    && String(form.projectName || "").trim(),
  );
  if (stageId === "products") return form.products.length > 0 && form.products.every((product) => {
    const hasManualChoices = orderSource.value === "crm_project" || (String(product.makeBuy || "").trim() && String(product.customized || "").trim());
    return product.name && hasManualChoices && Number(product.quantity) > 0 && product.unit;
  });
  if (stageId === "fees") return form.fees.length > 0 && form.fees.every((fee) => fee.name && fee.owner && (fee.amount === "" || Number(fee.amount) >= 0));
  if (stageId === "payment") return form.paymentPlan?.mode === "manual" ? Boolean(String(form.paymentPlan.manualTerm || "").trim()) : Number(form.paymentPlan?.advancePercent) >= 0 && Number(form.paymentPlan?.advancePercent) <= 100;
  if (stageId === "delivery") {
    return Boolean(form.deliveryDate || form.deliveryInfo?.date)
      && ["leadTimeText", "address", "packageRequirement", "transportRequirement"]
        .every((key) => Boolean(String(form.deliveryInfo?.[key] || "").trim()));
  }
  if (stageId === "clauses") return clauseFields.every((field) => String(form.clauses?.[field.key] || "").trim()) && Boolean(String(form.contractAttachmentsText || "").trim());
  return false;
}

function contractStageStatusLabel(stageId) {
  return stageComplete(stageId) ? "已填写" : "待补充";
}

function normalizeContractFee(fee = {}) {
  const empty = emptyContractFee(String(fee.name || "").trim());
  return {
    ...empty,
    ...fee,
    amount: fee.amount === null || fee.amount === undefined ? "" : fee.amount,
    budgetDetail: {
      ...empty.budgetDetail,
      ...(fee.budgetDetail && typeof fee.budgetDetail === "object" ? fee.budgetDetail : {}),
    },
  };
}

function normalizeFixedContractFees(fees = []) {
  const source = Array.isArray(fees) ? fees : [];
  return CONTRACT_FEE_NAMES.map((name) => {
    const exactMatch = source.find((fee) => String(fee?.name || "").trim() === name);
    const compatibleMatch = source.find((fee) => feeMode(fee?.name) === feeMode(name));
    return normalizeContractFee({ ...(exactMatch || compatibleMatch || {}), name });
  });
}

function contractFeeDescription(fee) {
  return String(fee?.note || fee?.budgetDetail?.formulaDetail || "");
}

function updateContractFeeDescription(fee, value) {
  if (!fee) return;
  if (!fee.budgetDetail || typeof fee.budgetDetail !== "object") fee.budgetDetail = {};
  fee.note = String(value || "");
  if (!fee.note.trim()) fee.budgetDetail.formulaDetail = "";
  markFeeManual(fee);
}

function feeBudgetLineKey(line, index) {
  return String(line?.id || line?.productNo || line?.productCode || `line-${index + 1}`);
}

function feeBudgetModeLabel(mode) {
  return {
    transport: "运输费用",
    unload: "卸货费用",
    stairs: "搬楼费用",
    install: "安装费用",
    debug: "上门调试费用",
    manual: "手工费用",
  }[mode] || "手工费用";
}

function feeBudgetUnitLabel(mode) {
  return mode === "transport" ? "每公里单价（元/公里）" : `${feeBudgetModeLabel(mode)}体积单价（元/m³）`;
}

function cloneValue(value, fallback = {}) {
  try {
    return JSON.parse(JSON.stringify(value));
  } catch {
    return fallback;
  }
}

function feeBudgetCalculationFor(fee, estimate = fee?.budgetDetail || {}) {
  return calculateContractFee({
    fee,
    lines: form.products,
    estimate,
    defaults: contractFeeBudgetDefaults.value,
    productServiceDefaults: productLibraryServiceDefaults.value,
    deliveryInfo: form.deliveryInfo,
  });
}

function markFeeManual(fee) {
  if (!fee || !fee.budgetDetail || typeof fee.budgetDetail !== "object") return;
  fee.budgetDetail.autoCalculated = false;
}

function recalculateAutoContractFees() {
  if (!Array.isArray(form.fees) || !form.fees.length) return;
  for (const fee of form.fees) {
    // Existing contracts are snapshots.  Only the transient, id-less rows
    // created for a new order follow current settings while the draft is open.
    if (fee?.id || fee?.budgetDetail?.autoCalculated !== true) continue;
    const prior = fee.budgetDetail && typeof fee.budgetDetail === "object" ? fee.budgetDetail : {};
    const estimate = {
      distance: prior.distance,
      temp: prior.temp,
      manualAmount: prior.manualAmount,
    };
    const calculation = feeBudgetCalculationFor(fee, estimate);
    fee.amount = calculation.amount;
    fee.budgetDetail = {
      ...budgetDetailFromCalculation(calculation, prior),
      autoCalculated: true,
    };
  }
  updateShippingFeeMirror();
}

function openContractFeeBudget(fee) {
  if (!fee) return;
  feeBudgetTarget.value = fee;
  const detail = fee.budgetDetail && typeof fee.budgetDetail === "object" ? fee.budgetDetail : {};
  const mode = feeMode(fee.name);
  Object.assign(feeBudgetDraft, {
    distance: detail.distance ?? form.deliveryInfo?.distanceKm ?? form.deliveryInfo?.distance ?? "",
    kmPrice: detail.kmPrice ?? contractFeeBudgetDefaults.value.transportKmPrice,
    unitPrice: detail.unitPrice ?? (mode === "unload" ? contractFeeBudgetDefaults.value.unloadUnitPrice : contractFeeBudgetDefaults.value.stairsUnitPrice),
    travelFee: detail.travelFee ?? contractFeeBudgetDefaults.value.debugTravelFee,
    manualAmount: detail.manualAmount ?? (fee.amount === "" ? "" : fee.amount),
    temp: cloneValue(detail.temp, {}),
  });
  for (const [index, line] of form.products.entries()) {
    const key = feeBudgetLineKey(line, index);
    if (!feeBudgetDraft.temp[key] || typeof feeBudgetDraft.temp[key] !== "object") feeBudgetDraft.temp[key] = {};
  }
}

function closeContractFeeBudget() {
  feeBudgetTarget.value = null;
  feeBudgetDraft.temp = {};
}

function feeBudgetTemp(row) {
  const key = String(row?.lineId || "");
  if (!feeBudgetDraft.temp[key] || typeof feeBudgetDraft.temp[key] !== "object") feeBudgetDraft.temp[key] = {};
  return feeBudgetDraft.temp[key];
}

function saveContractFeeBudget() {
  const fee = feeBudgetTarget.value;
  if (!fee) return;
  const calculation = feeBudgetCalculationFor(fee, feeBudgetDraft);
  fee.amount = calculation.amount;
  fee.budgetDetail = {
    ...budgetDetailFromCalculation(calculation, fee.budgetDetail),
    autoCalculated: false,
  };
  fee.note = calculation.formulaDetail;
  closeContractFeeBudget();
  updateShippingFeeMirror();
}

function feeBudgetSourceText(row) {
  if (row.serviceSourceType === "temporary") return "当前订单临时值";
  if (row.serviceSourceType === "settings-product") return "来自产品服务单价设置";
  if (row.serviceSourceType === "settings") return "来自合同费用设置";
  if (row.serviceSourceType === "product") return `来自产品资料：${productNameForFeeRow(row)}`;
  return "缺少资料时按当前默认值";
}

function productNameForFeeRow(row) {
  return String(row?.line?.name || row?.line?.productName || "产品").trim() || "产品";
}

function initializeExternalContractDefaults() {
  if (!form.orderDate) form.orderDate = todayIso();
  if (!form.proposedSignDate) form.proposedSignDate = form.orderDate;
  if (!form.contractType) form.contractType = "standard";
  if (form.contractType === "standard" && !isInternalOrder.value && crmCompanyEntitiesLoaded.value) {
    applyCrmSigningCompany(preferredCrmSigningCompany(), { fallbackToFirst: true });
  }
  if (!form.paymentPlan || typeof form.paymentPlan !== "object") form.paymentPlan = { mode: "standard", advancePercent: 30, manualTerm: "" };
  if (form.paymentPlan.mode === "preset") {
    form.paymentPlan.manualTerm = String(form.paymentPlan.manualTerm || form.paymentPlan.presetTerm || form.paymentTerms || "").trim();
    form.paymentPlan.mode = "manual";
  } else {
    form.paymentPlan.mode = form.paymentPlan.mode === "manual" ? "manual" : "standard";
  }
  delete form.paymentPlan.presetTerm;
  if (form.paymentPlan.source === "preset") delete form.paymentPlan.source;
  form.paymentPlan.advancePercent = Math.min(100, Math.max(0, Number(form.paymentPlan.advancePercent ?? form.paymentPercent ?? 30) || 0));
  form.paymentPercent = form.paymentPlan.advancePercent;
  if (form.paymentPlan.mode === "manual") form.paymentTerms = String(form.paymentPlan.manualTerm || "").trim();
  form.fees = normalizeFixedContractFees(form.fees);
  recalculateAutoContractFees();
  if (!form.clauses || typeof form.clauses !== "object") form.clauses = {};
  if (form.contractType === "standard") {
    for (const field of clauseFields) {
      if (!String(form.clauses[field.key] || "").trim() && standardContractClauses.value[field.key]) form.clauses[field.key] = standardContractClauses.value[field.key];
    }
  }
  if (!form.internalData || typeof form.internalData !== "object") form.internalData = { grossProfit: "", grossMargin: "", reviewNote: "", supplierPayment: "" };
  form.internalData.grossMargin = form.internalData.grossMargin || "";
  if (!form.deliveryInfo || typeof form.deliveryInfo !== "object") form.deliveryInfo = {};
  if (!Object.prototype.hasOwnProperty.call(form.deliveryInfo, "date")) form.deliveryInfo.date = "";
  const deliveryDefaults = {
    logisticsUnit: logisticsModes.value[0] || "",
    unload: unloadRequirements.value[0] || "",
    upstairs: upstairsRequirements.value[0] || "",
    installation: installationRequirements.value[0] || "",
    feeOwner: shippingFeeOwners.value[0] || "",
  };
  for (const [key, value] of Object.entries(deliveryDefaults)) if (!String(form.deliveryInfo[key] || "").trim()) form.deliveryInfo[key] = value;
  if (form.contractType === "standard" && !String(form.deliveryInfo.leadTimeText || "").trim()) {
    form.deliveryInfo.leadTimeText = signingUnitProfile(form.signingUnit).deliveryLeadTime;
  }
  if (!form.deliveryInfo.address && (form.customerAddress || form.customerContact || form.customerPhone)) {
    form.deliveryInfo.address = deliveryRecipientSummary(form.customerAddress, form.customerContact, form.customerPhone);
  }
  if (!form.deliveryDate && form.deliveryInfo.date) form.deliveryDate = form.deliveryInfo.date;
  if (!form.deliveryDate) syncDeliveryDateFromProducts();
}

function resetExternalContractDraft({ preserveCustomer = false } = {}) {
  const customer = preserveCustomer ? {
    customerName: form.customerName,
    customerContact: form.customerContact,
    customerPhone: form.customerPhone,
    customerAddress: form.customerAddress,
    customerBusinessInfo: cloneDraft(form.customerBusinessInfo) || emptyCustomerBusinessInfo(),
  } : {};
  crmCustomerDetailRequestSequence.value += 1;
  crmCustomerDetailLoading.value = false;
  customerBusinessInfoEditing.value = false;
  customerBusinessInfoSaving.value = false;
  customerBusinessInfoError.value = "";
  Object.assign(customerBusinessInfoDraft, emptyCustomerBusinessInfo());
  Object.assign(crmCustomerAutofill, { address: "", consignee: "", phone: "" });
  selectedCrmCompanyEntityId.value = "";
  crmSigningUnitMatchError.value = "";
  Object.assign(form, {
    contract: "",
    contractNo: "",
    contractType: "standard",
    signingUnit: "",
    proposedSignDate: todayIso(),
    customerContact: customer.customerContact || "",
    customerPhone: customer.customerPhone || "",
    customerAddress: customer.customerAddress || "",
    customerBusinessInfo: customer.customerBusinessInfo || emptyCustomerBusinessInfo(),
    paymentTerms: "",
    paymentPercent: 30,
    paymentPlan: { mode: "standard", advancePercent: 30, manualTerm: "" },
    deliveryDate: "",
    deliveryInfo: {
      date: "",
      leadTimeText: "",
      address: deliveryRecipientSummary(customer.customerAddress, customer.customerContact, customer.customerPhone),
      consignee: "",
      phone: customer.customerPhone || "",
      packageRequirement: "",
      transportRequirement: "",
      logisticsUnit: logisticsModes.value[0] || "",
      unload: unloadRequirements.value[0] || "",
      upstairs: upstairsRequirements.value[0] || "",
      installation: installationRequirements.value[0] || "",
      feeOwner: shippingFeeOwners.value[0] || "",
      feeAmount: "",
      feeUnknown: false,
      unloadFeeAmount: "",
      unloadFeeUnknown: false,
      upstairsFeeAmount: "",
      upstairsFeeUnknown: false,
      installationFeeAmount: "",
      installationFeeUnknown: false,
    },
    fees: defaultContractFees(),
    clauses: { ...standardContractClauses.value },
    internalData: { grossProfit: "", grossMargin: "", reviewNote: "", supplierPayment: "" },
    contractAttachmentsText: "",
    orderAttachmentsText: "",
  });
  initializeExternalContractDefaults();
}

function syncDeliveryDateFromProducts() {
  const dates = form.products.map((product) => String(product?.dueDate || "").trim()).filter(Boolean).sort();
  if (!form.deliveryDate && dates.length) form.deliveryDate = dates.at(-1);
  if (!form.deliveryInfo.date && form.deliveryDate) form.deliveryInfo.date = form.deliveryDate;
}

function validationFailure(message, { stageId = "", selector = "" } = {}) {
  validationFocusRequest.value = { stageId, selector };
  return message;
}

function revealValidationTarget(target) {
  if (!target) return;
  const horizontalViewport = target.closest?.(".order-product-subform-viewport");
  if (horizontalViewport) {
    const viewportRect = horizontalViewport.getBoundingClientRect();
    const targetRect = target.getBoundingClientRect();
    const padding = 12;
    if (targetRect.left < viewportRect.left + padding) {
      horizontalViewport.scrollLeft += targetRect.left - viewportRect.left - padding;
    } else if (targetRect.right > viewportRect.right - padding) {
      horizontalViewport.scrollLeft += targetRect.right - viewportRect.right + padding;
    }
  }

  const drawerBody = createOrderDialogRef.value?.querySelector(".create-order-drawer-body");
  if (drawerBody) {
    const bodyRect = drawerBody.getBoundingClientRect();
    const targetRect = target.getBoundingClientRect();
    const padding = 16;
    if (targetRect.top < bodyRect.top + padding) {
      drawerBody.scrollTop += targetRect.top - bodyRect.top - padding;
    } else if (targetRect.bottom > bodyRect.bottom - padding) {
      drawerBody.scrollTop += targetRect.bottom - bodyRect.bottom + padding;
    }
  }
  target.focus?.({ preventScroll: true });
}

function focusValidationTarget() {
  const request = validationFocusRequest.value || {};
  if (request.stageId && request.stageId in externalStageOpen) {
    openExternalStage(request.stageId);
  }
  nextTick(() => {
    const root = createOrderDialogRef.value;
    const stage = request.stageId ? root?.querySelector(`[data-ai-stage="${request.stageId}"]`) : null;
    const requested = request.selector
      ? stage?.querySelector(request.selector) || root?.querySelector(request.selector)
      : null;
    const target = requested?.matches?.(":disabled")
      ? null
      : requested || stage?.querySelector(".contract-stage-header") || errorAlertRef.value;
    revealValidationTarget(target || errorAlertRef.value);
  });
}

function handleCrmContractChange() {
  if (selectedCrmContract.value) hydrateCrmContractSelection(selectedCrmContract.value);
  else if (orderSource.value === "crm_project") {
    applyCrmSigningCompany(crmSigningCompanyFromProject(selectedCrmProject.value), {
      fallbackToFirst: true,
      sourceLabel: "CRM 商机",
    });
  }
  openExternalStage("basic");
}

function attachmentNames(value) {
  return String(value || "")
    .split("\n")
    .map((item) => item.trim())
    .filter(Boolean);
}

function buildDeliveryInfoPayload() {
  return {
    ...(form.deliveryInfo || {}),
    date: String(form.deliveryDate || form.deliveryInfo?.date || "").trim(),
    standardLeadDays: contractStandardLeadDays.value,
    address: String(form.deliveryInfo?.address || deliveryRecipientSummary(form.customerAddress, form.customerContact, form.customerPhone)).trim(),
    consignee: String(form.deliveryInfo?.consignee || form.customerContact || "").trim(),
    phone: String(form.deliveryInfo?.phone || form.customerPhone || "").trim(),
  };
}

function buildContractDraftPayload(orderNo, orderProducts = []) {
  form.fees = normalizeFixedContractFees(form.fees);
  recalculateAutoContractFees();
  const paymentMode = form.paymentPlan?.mode === "manual" ? "manual" : "standard";
  const paymentPlan = paymentMode === "manual"
    ? { mode: "manual", manualTerm: String(form.paymentPlan?.manualTerm || "").trim() }
    : { mode: "standard", advancePercent: Number(form.paymentPlan?.advancePercent ?? form.paymentPercent ?? 30) };
  const lines = form.products.map((product, index) => {
    const orderProduct = orderProducts[index] || {};
    const quantity = Number(product?.quantity || 0);
    const unitPrice = Number(product?.unitPrice || 0);
    const costPrice = Number(product?.costPrice || 0);
    const productNo = String(orderProduct.productNo || product?.productNo || `${orderNo}-P${String(index + 1).padStart(2, "0")}`);
    const customFiles = attachmentNames(product?.customFilesText);
    const productType = String(product?.productType || (product?.customized === "yes" ? "custom" : "standard"));
    return {
      productNo,
      productCode: String(product?.productCode || product?.kingdeeCode || "").trim(),
      productName: String(product?.name || "").trim(),
      name: String(product?.name || "").trim(),
      productType,
      specification: String(product?.specification || "").trim(),
      brand: String(product?.brandModel || "").trim(),
      quantity: Number.isFinite(quantity) ? quantity : 0,
      unit: String(product?.unit || "").trim(),
      unitPrice: Number.isFinite(unitPrice) ? unitPrice : 0,
      costPrice: Number.isFinite(costPrice) ? costPrice : 0,
      taxRate: Number.isFinite(Number(product?.taxRate)) ? Number(product.taxRate) : 13,
      standardLeadDays: productStandardLeadDays(product),
      description: String(product?.requirement || product?.customContent || "").trim(),
      requirement: String(product?.requirement || product?.customContent || "").trim(),
      remark: String(product?.remark || "").trim(),
      customFiles,
      attachments: customFiles,
      customRequirements: {
        ...(product?.customRequirements || {}),
        makeBuy: String(product?.makeBuy || "").trim(),
        customized: product?.customized === true || product?.customized === "yes" || productType === "custom",
        customContent: String(product?.customContent || "").trim(),
        files: customFiles,
      },
    };
  });
  const deliveryInfo = buildDeliveryInfoPayload();
  const grossProfit = Number(contractGrossProfit.value.toFixed(2));
  const grossMargin = Number(contractGrossMargin.value.toFixed(2));
  return {
    contractNo: String(form.contractNo || "").trim(),
    contractType: form.contractType === "nonstandard" ? "nonstandard" : "standard",
    signingUnit: String(form.signingUnit || "").trim(),
    signingUnitProfile: form.contractType === "standard" ? signingUnitProfile(form.signingUnit) : {},
    ...(form.contractType === "standard" && selectedCrmCompanyEntityId.value
      ? { crmCompanyEntityId: selectedCrmCompanyEntityId.value }
      : {}),
    customerName: String(form.customerName || "").trim(),
    customerContact: String(form.customerContact || "").trim(),
    customerPhone: String(form.customerPhone || "").trim(),
    customerAddress: String(form.customerAddress || "").trim(),
    projectName: String(form.projectName || "").trim(),
    proposedSignDate: String(form.proposedSignDate || form.orderDate || "").trim(),
    deliveryDate: String(form.deliveryDate || form.deliveryInfo?.date || "").trim(),
    paymentTerms: String(paymentMode === "manual" ? paymentPlan.manualTerm : (form.paymentTerms || orderPaymentTerms.value[0] || "")).trim(),
    paymentPercent: Number(form.paymentPlan?.advancePercent ?? form.paymentPercent ?? 30),
    paymentPlan,
    deliveryInfo,
    clauses: { ...(form.clauses || {}) },
    internalData: {
      ...(form.internalData || {}),
      grossProfit: String(form.internalData?.grossProfit || grossProfit),
      grossMargin: String(form.internalData?.grossMargin || grossMargin),
    },
    attachments: attachmentNames(form.contractAttachmentsText),
    lines,
    fees: (form.fees || []).map((fee) => {
      const budgetDetail = fee?.budgetDetail && typeof fee.budgetDetail === "object" ? { ...fee.budgetDetail } : {};
      // autoCalculated is a local draft hint.  Persist the calculated values
      // and formula, but never let a later settings refresh reinterpret them.
      delete budgetDetail.autoCalculated;
      return {
        name: String(fee?.name || "").trim(),
        owner: String(fee?.owner || "").trim(),
        amount: fee?.amount === "" || fee?.amount === null || fee?.amount === undefined ? "" : Number(fee.amount),
        budgetDetail,
        note: String(fee?.note || budgetDetail.formulaDetail || "").trim(),
      };
    }),
  };
}

function normalizedOrderPaymentTerm() {
  const options = orderPaymentTerms.value;
  const requested = String(form.paymentTerms || "").trim();
  return options.includes(requested) ? requested : (options[0] || "");
}

const previewContract = computed(() => ({
  contractNo: form.contractNo || "待生成",
  contractType: form.contractType,
  signingUnit: form.signingUnit,
  signingUnitProfile: form.contractType === "standard" ? signingUnitProfile(form.signingUnit) : {},
  customerName: form.customerName,
  customerContact: form.customerContact,
  customerPhone: form.customerPhone,
  customerAddress: form.customerAddress,
  projectName: form.projectName,
  proposedSignDate: form.proposedSignDate || form.orderDate,
  deliveryDate: form.deliveryDate || form.deliveryInfo?.date,
  paymentTerms: contractPaymentTermText.value,
  paymentPercent: form.paymentPlan?.advancePercent ?? form.paymentPercent,
  paymentPlan: form.paymentPlan,
  deliveryInfo: buildDeliveryInfoPayload(),
  clauses: form.clauses,
  internalData: form.internalData,
  attachments: attachmentNames(form.contractAttachmentsText),
  lines: form.products.map((product, index) => ({
    productNo: product.productNo || `TEMP-${index + 1}`,
    productCode: product.productCode,
    productName: product.name,
    name: product.name,
    specification: product.specification,
    unit: product.unit,
    quantity: product.quantity,
    unitPrice: product.unitPrice,
    amount: productAmount(product),
    taxRate: product.taxRate,
    brand: product.brandModel,
    productType: product.productType,
    remark: product.remark || product.customContent,
  })),
  fees: form.fees,
}));
const previewOrder = computed(() => ({
  title: form.projectName,
  customer: form.customerName,
  shipDate: form.deliveryDate || form.deliveryInfo?.date,
  warrantyPeriod: form.warrantyPeriod,
  products: form.products,
  attachments: attachmentNames(form.orderAttachmentsText),
}));

function openContractPreview() {
  initializeExternalContractDefaults();
  previewOpen.value = true;
}

function exportContract() {
  initializeExternalContractDefaults();
  exportOpen.value = true;
}

function confirmContractExport(format) {
  exportOpen.value = false;
  previewRef.value?.download?.(format);
}

function handleContractTypeChange() {
  form.contractType = form.contractType === "nonstandard" ? "nonstandard" : "standard";
  if (form.contractType === "standard") {
    loadCrmCompanyEntities().then(() => {
      if (!isInternalOrder.value && form.contractType === "standard") {
        applyCrmSigningCompany(preferredCrmSigningCompany(), { fallbackToFirst: true });
      }
    });
    for (const field of clauseFields) if (!String(form.clauses?.[field.key] || "").trim() && standardContractClauses.value[field.key]) form.clauses[field.key] = standardContractClauses.value[field.key];
  } else {
    // Non-standard contracts do not use one of our legal entities as a
    // signing-unit choice; keep the value empty so the backend can distinguish
    // it from a standard contract.
    form.signingUnit = "";
    selectedCrmCompanyEntityId.value = "";
    crmSigningUnitMatchError.value = "";
  }
}

function handleProductAttachmentChange(index, event) {
  const product = form.products[index];
  if (!product) return;
  const names = Array.from(event?.target?.files || []).map((file) => file.name).filter(Boolean);
  if (!names.length) return;
  const existing = attachmentNames(product.customFilesText);
  product.customFilesText = [...new Set([...existing, ...names])].join("\n");
  if (event?.target) event.target.value = "";
}

function setPaymentMode(mode) {
  if (!["standard", "manual"].includes(mode)) return;
  form.paymentPlan.mode = mode;
  if (mode === "standard") form.paymentTerms = normalizedOrderPaymentTerm();
  if (mode === "manual") form.paymentTerms = String(form.paymentPlan.manualTerm || "").trim();
}

function handlePaymentModeKeydown(event) {
  const modes = ["standard", "manual"];
  const direction = ["ArrowRight", "ArrowDown"].includes(event.key)
    ? 1
    : ["ArrowLeft", "ArrowUp"].includes(event.key)
      ? -1
      : 0;
  let targetIndex = -1;
  const currentIndex = Math.max(0, modes.indexOf(form.paymentPlan.mode));
  if (event.key === "Home") targetIndex = 0;
  else if (event.key === "End") targetIndex = modes.length - 1;
  else if (direction) targetIndex = (currentIndex + direction + modes.length) % modes.length;
  if (targetIndex < 0) return;
  event.preventDefault();
  const targetMode = modes[targetIndex];
  const tablist = event.currentTarget?.closest("[role='tablist']");
  setPaymentMode(targetMode);
  nextTick(() => tablist?.querySelector(`[data-payment-mode-tab="${targetMode}"]`)?.focus({ preventScroll: true }));
}

function handleDeliveryDateInput(value) {
  const next = String(value || "").trim();
  form.deliveryDate = next;
  form.deliveryInfo.date = next;
}

function contractFeeByName(name) {
  const target = String(name || "").trim();
  return form.fees.find((fee) => String(fee?.name || "").trim() === target) || null;
}

function updateShippingFeeMirror() {
  const freight = contractFeeByName("运输费用");
  const unload = contractFeeByName("卸货费用");
  const upstairs = contractFeeByName("搬楼费用");
  const install = contractFeeByName("安装费用");
  const unknown = (fee) => !fee || fee.owner === "费用暂不确定" || fee.amount === "" || fee.amount === null || fee.amount === undefined;
  const ownerText = (fee) => fee?.owner === "我方承担" ? "供方承担" : "客户承担";
  Object.assign(form.deliveryInfo, {
    feeOwner: ownerText(freight),
    feeAmount: unknown(freight) ? 0 : Number(freight.amount || 0),
    feeUnknown: unknown(freight),
    unloadFeeAmount: unknown(unload) ? 0 : Number(unload.amount || 0),
    unloadFeeUnknown: unknown(unload),
    upstairsFeeAmount: unknown(upstairs) ? 0 : Number(upstairs.amount || 0),
    upstairsFeeUnknown: unknown(upstairs),
    installationFeeAmount: unknown(install) ? 0 : Number(install.amount || 0),
    installationFeeUnknown: unknown(install),
  });
}

const internalShipDate = computed(() => internalForm.products
  .map((product) => String(product?.dueDate || "").trim())
  .filter(Boolean)
  .sort()
  .at(-1) || "");

function internalEmployeeName(item) {
  return String(item?.rawName || item?.name || item?.userName || item?.id || "").trim();
}

function selectInternalApplicant() {
  internalForm.applicant = internalEmployeeName(selectedInternalApplicant.value);
}

async function loadInternalResources({ force = false } = {}) {
  if (internalResourcesLoading.value) return;
  if (internalResourcesLoaded.value && !force) return;
  const sequence = ++internalResourceRequestSequence.value;
  internalResourcesLoading.value = true;
  internalResourcesError.value = "";
  try {
    const [settings, directory] = await Promise.all([
      loadBusinessSettings({ force }),
      productionOrderApi.approvalDirectory(),
    ]);
    if (sequence !== internalResourceRequestSequence.value) return;
    const attributeSetting = (settings || []).find((item) => item?.key === "internal_order_attributes");
    internalAttributes.value = Array.isArray(attributeSetting?.value) ? attributeSetting.value : [];
    internalEmployees.value = Array.isArray(directory?.items) ? directory.items : [];
    internalResourcesLoaded.value = true;
    if (internalForm.internalAttribute && !internalAttributeOptions.value.includes(internalForm.internalAttribute)) {
      internalForm.internalAttribute = "";
    }
    if (internalForm.applicantId && !selectedInternalApplicant.value) {
      internalForm.applicantId = "";
      internalForm.applicant = "";
    }
  } catch (reason) {
    if (sequence === internalResourceRequestSequence.value) {
      internalResourcesError.value = reason instanceof Error ? reason.message : "内部订单选项加载失败";
      internalResourcesLoaded.value = false;
    }
  } finally {
    if (sequence === internalResourceRequestSequence.value) internalResourcesLoading.value = false;
  }
}

const filteredCrmProjects = computed(() => {
  return crmProjects.value || [];
});

function fixedOverlayStyle(anchor, { minWidth = 180, estimatedHeight = 180 } = {}) {
  if (!anchor?.getBoundingClientRect || typeof window === "undefined") return {};
  const rect = anchor.getBoundingClientRect();
  const viewportWidth = Math.max(320, window.innerWidth || 320);
  const width = Math.min(Math.max(minWidth, rect.width), viewportWidth - 16);
  const left = Math.min(Math.max(8, rect.left), viewportWidth - width - 8);
  const belowTop = rect.bottom + 5;
  const aboveTop = rect.top - estimatedHeight - 5;
  const top = belowTop + estimatedHeight > (window.innerHeight || 640) - 8 && aboveTop >= 8
    ? aboveTop
    : belowTop;
  return {
    top: `${Math.round(Math.max(8, top))}px`,
    left: `${Math.round(left)}px`,
    width: `${Math.round(width)}px`,
  };
}

function updateCrmProjectOptionsPosition() {
  if (!crmProjectPickerOpen.value) return;
  crmProjectOptionsStyle.value = fixedOverlayStyle(crmProjectPickerRoot.value, {
    minWidth: 280,
    estimatedHeight: 280,
  });
}

function updateProductCodeOptionsPosition() {
  if (!productCodePickerOpen.value || !productCodeAnchor.value) return;
  // On first open the picker only contains the loading row. Use that small
  // real/estimated height so it stays attached to the input instead of
  // jumping hundreds of pixels upward. Once results render, recalculate with
  // the actual popover height and flip only when it truly cannot fit below.
  const pickerHeight = productCodePicker.value?.getBoundingClientRect?.().height || 72;
  productCodeOptionsStyle.value = fixedOverlayStyle(productCodeAnchor.value, {
    minWidth: 420,
    estimatedHeight: Math.max(72, Math.min(320, pickerHeight)),
  });
}

function updateFloatingOverlayPositions() {
  updateCrmProjectOptionsPosition();
  updateProductCodeOptionsPosition();
}

function resetCrmProjectSelection() {
  selectedCrmProjectId.value = "";
  selectedCrmProject.value = null;
  selectedCrmCustomer.value = null;
  crmProducts.value = [];
  crmContracts.value = [];
  crmContractLoading.value = false;
  selectedCrmContractId.value = "";
  crmOpportunityControl.value = null;
  form.customerName = "";
  form.contract = "";
  form.projectName = "";
  form.sales = "";
  form.orderType = "";
  form.products = [];
  resetExternalContractDraft();
}

function crmCustomerId(value) {
  return String(
    value?.customerId
      || value?.id
      || value?.customer?.customerId
      || value?.customer?.id
      || "",
  ).trim();
}

function crmCustomerName(value) {
  return String(
    value?.name
      || value?.fullName
      || value?.shortName
      || value?.customerName
      || value?.customer?.name
      || value?.customer?.fullName
      || value?.customer?.shortName
      || "",
  ).trim();
}

function normalizeCrmCustomer(value) {
  if (!value || typeof value !== "object") return null;
  const nested = value.customer && typeof value.customer === "object" ? value.customer : {};
  const id = crmCustomerId(value);
  if (!id) return null;
  return {
    ...nested,
    ...value,
    id,
    customerId: id,
    name: crmCustomerName(value) || crmCustomerName(nested) || id,
  };
}

function crmCustomerFromProject(project) {
  if (!project || typeof project !== "object") return null;
  const rawCustomer = project.customer && typeof project.customer === "object"
    ? project.customer
    : project.customerInfo && typeof project.customerInfo === "object"
      ? project.customerInfo
      : project.crmCustomer && typeof project.crmCustomer === "object"
        ? project.crmCustomer
        : null;
  const customer = normalizeCrmCustomer(rawCustomer);
  const id = String(project.customerId || project.crmCustomerId || project.customer_id || customer?.id || "").trim();
  if (!id) return null;
  return normalizeCrmCustomer({
    ...(customer || {}),
    id,
    customerId: id,
    name: project.customerName || project.customer_name || project.crmCustomerName || customer?.name || (typeof project.customer === "string" ? project.customer : ""),
    shortName: project.customerShortName || project.customer_short_name || customer?.shortName || "",
    fullName: project.customerFullName || project.customer_full_name || customer?.fullName || "",
    province: project.customerProvince || customer?.province || "",
    city: project.customerCity || customer?.city || "",
    contactName: project.customerContact || project.contactName || customer?.contactName || customer?.contact || "",
    phone: project.customerPhone || project.phone || customer?.phone || "",
    businessPhone: project.customerBusinessPhone || customer?.businessPhone || "",
    businessAddress: project.customerAddress || project.address || customer?.businessAddress || customer?.address || "",
  });
}

function customerBusinessInfoFrom(customer) {
  const source = customer && typeof customer === "object" ? customer : {};
  return {
    fullName: String(source.fullName || "").trim(),
    taxNumber: String(source.taxNumber || "").trim(),
    bankName: String(source.bankName || "").trim(),
    bankAccount: String(source.bankAccount || "").trim(),
    businessAddress: String(source.businessAddress || "").trim(),
    businessPhone: String(source.businessPhone || "").trim(),
  };
}

function syncCustomerBusinessInfo(customer) {
  const next = customerBusinessInfoFrom(customer);
  form.customerBusinessInfo = next;
  Object.assign(customerBusinessInfoDraft, next);
  customerBusinessInfoEditing.value = false;
  customerBusinessInfoError.value = "";
}

function applyCrmCustomerRecord(customer, { overwriteDelivery = false } = {}) {
  const selected = normalizeCrmCustomer(customer);
  selectedCrmCustomer.value = selected;
  form.customerName = crmCustomerName(selected);
  form.customerContact = String(selected?.contactName || selected?.contact || selected?.primaryContact || "").trim();
  form.customerPhone = String(selected?.phone || selected?.businessPhone || selected?.contactPhone || "").trim();
  form.customerAddress = String(selected?.businessAddress || selected?.address || "").trim();
  syncCustomerBusinessInfo(selected);
  syncCustomerDeliveryFields(selected, { overwrite: overwriteDelivery });
  return selected;
}

async function loadCrmCustomerDetail(customer, { overwriteDelivery = false } = {}) {
  const normalized = normalizeCrmCustomer(customer);
  const customerId = crmCustomerId(normalized);
  if (!customerId) return null;
  const sequence = crmCustomerDetailRequestSequence.value + 1;
  crmCustomerDetailRequestSequence.value = sequence;
  crmCustomerDetailLoading.value = true;
  customerBusinessInfoError.value = "";
  try {
    const response = await productionOrderApi.crmCustomer(customerId);
    if (sequence !== crmCustomerDetailRequestSequence.value || crmCustomerId(selectedCrmCustomer.value) !== customerId) return null;
    const detail = normalizeCrmCustomer(response?.item || response);
    if (!detail) throw new Error("CRM客户详情格式不正确");
    return applyCrmCustomerRecord({ ...normalized, ...detail }, { overwriteDelivery });
  } catch (reason) {
    if (sequence === crmCustomerDetailRequestSequence.value && crmCustomerId(selectedCrmCustomer.value) === customerId) {
      customerBusinessInfoError.value = reason instanceof Error ? reason.message : "客户工商信息读取失败";
    }
    return null;
  } finally {
    if (sequence === crmCustomerDetailRequestSequence.value) crmCustomerDetailLoading.value = false;
  }
}

function customerBusinessInfoValue(key) {
  const source = customerBusinessInfoEditing.value ? customerBusinessInfoDraft : form.customerBusinessInfo;
  return String(source?.[key] || "");
}

function beginCustomerBusinessInfoEdit() {
  if (!selectedCrmCustomer.value || selectedCrmCustomer.value.canEdit !== true || crmCustomerDetailLoading.value) return;
  Object.assign(customerBusinessInfoDraft, emptyCustomerBusinessInfo(), form.customerBusinessInfo || {});
  customerBusinessInfoError.value = "";
  customerBusinessInfoEditing.value = true;
  nextTick(() => createOrderDialogRef.value?.querySelector("[data-ai-field='crm-customer-business-full-name']")?.focus({ preventScroll: true }));
}

function updateCustomerBusinessInfoDraft(key, value) {
  if (!customerBusinessInfoEditing.value || !customerBusinessFields.some((field) => field.key === key)) return;
  customerBusinessInfoDraft[key] = String(value ?? "");
}

function cancelCustomerBusinessInfoEdit() {
  Object.assign(customerBusinessInfoDraft, emptyCustomerBusinessInfo(), form.customerBusinessInfo || {});
  customerBusinessInfoEditing.value = false;
  customerBusinessInfoError.value = "";
  nextTick(() => createOrderDialogRef.value?.querySelector("[data-ai-action='crm-customer.business-info.edit']")?.focus({ preventScroll: true }));
}

async function refreshCrmCustomerAfterConflict(customerId) {
  try {
    const response = await productionOrderApi.crmCustomer(customerId);
    if (crmCustomerId(selectedCrmCustomer.value) !== customerId) return false;
    const latest = normalizeCrmCustomer(response?.item || response);
    if (!latest) return false;
    const merged = normalizeCrmCustomer({ ...selectedCrmCustomer.value, ...latest });
    selectedCrmCustomer.value = merged;
    form.customerName = crmCustomerName(merged);
    form.customerBusinessInfo = customerBusinessInfoFrom(merged);
    return true;
  } catch {
    return false;
  }
}

async function saveCustomerBusinessInfo() {
  if (!customerBusinessInfoEditing.value || customerBusinessInfoSaving.value) return false;
  const customerId = crmCustomerId(selectedCrmCustomer.value);
  if (!customerId) return false;
  customerBusinessInfoSaving.value = true;
  customerBusinessInfoError.value = "";
  try {
    const info = customerBusinessInfoFrom(customerBusinessInfoDraft);
    const response = await productionOrderApi.updateCrmCustomer(customerId, {
      businessInfoOnly: true,
      updatedAt: String(selectedCrmCustomer.value?.updatedAt || ""),
      ...info,
    });
    if (crmCustomerId(selectedCrmCustomer.value) !== customerId) return false;
    const saved = normalizeCrmCustomer(response?.item || response);
    if (!saved) throw new Error("客户工商信息保存失败");
    applyCrmCustomerRecord({ ...selectedCrmCustomer.value, ...saved });
    nextTick(() => createOrderDialogRef.value?.querySelector("[data-ai-action='crm-customer.business-info.edit']")?.focus({ preventScroll: true }));
    return true;
  } catch (reason) {
    const message = reason instanceof Error ? reason.message : "客户工商信息保存失败";
    if (reason?.code === "REVISION_CONFLICT") {
      const refreshed = await refreshCrmCustomerAfterConflict(customerId);
      customerBusinessInfoError.value = refreshed
        ? `${message}；已读取最新资料，请确认后再次保存`
        : message;
    } else {
      customerBusinessInfoError.value = message;
    }
    return false;
  } finally {
    customerBusinessInfoSaving.value = false;
  }
}

function buildCrmCustomerSnapshot(customer) {
  const customerRecord = normalizeCrmCustomer(customer);
  if (!customerRecord) return {};
  const normalized = {
    ...customerRecord,
    ...customerBusinessInfoFrom(form.customerBusinessInfo),
  };
  const id = crmCustomerId(normalized);
  const snapshot = {
    source: "crm",
    id,
    customerId: id,
  };
  for (const key of [
    "name", "shortName", "fullName", "taxNumber", "bankName", "bankAccount",
    "businessAddress", "businessPhone", "industry", "categoryLevel1",
    "categoryLevel2", "province", "city", "address", "contact", "phone",
    "level", "remark", "owner", "ownerUserId", "department", "departmentId",
  ]) {
    const value = String(normalized[key] ?? "").trim();
    if (value) snapshot[key] = value.slice(0, 512);
  }
  snapshot.snapshotAt = new Date().toISOString();
  return snapshot;
}

function syncCustomerDeliveryFields(customer, { overwrite = false } = {}) {
  if (!form.deliveryInfo) return;
  const selected = customer || {};
  const nextConsignee = String(selected.contactName || selected.contact || selected.primaryContact || "").trim();
  const nextPhone = String(selected.phone || selected.businessPhone || selected.contactPhone || "").trim();
  const nextAddress = deliveryRecipientSummary(
    selected.businessAddress || selected.address,
    nextConsignee,
    nextPhone,
  );
  const currentAddress = String(form.deliveryInfo.address || "").trim();
  const previousAddress = String(crmCustomerAutofill.address || "").trim();
  if (overwrite || !currentAddress || (previousAddress && currentAddress === previousAddress)) form.deliveryInfo.address = nextAddress;
  for (const [key, value] of [["consignee", nextConsignee], ["phone", nextPhone]]) {
    const current = String(form.deliveryInfo[key] || "").trim();
    const previousAutofill = String(crmCustomerAutofill[key] || "").trim();
    if (overwrite || !current || (previousAutofill && current === previousAutofill)) form.deliveryInfo[key] = value;
  }
  Object.assign(crmCustomerAutofill, { address: nextAddress, consignee: nextConsignee, phone: nextPhone });
}

function deliveryRecipientSummary(address, consignee, phone) {
  const parts = [
    String(address || "").trim(),
    String(consignee || "").trim() ? `收货人：${String(consignee).trim()}` : "",
    String(phone || "").trim() ? `联系电话：${String(phone).trim()}` : "",
  ];
  return parts.filter(Boolean).join("；");
}

function handleCustomerAddressInput(value) {
  const next = String(value || "").trim();
  const currentDelivery = String(form.deliveryInfo?.address || "").trim();
  const previousAutofill = String(crmCustomerAutofill.address || "").trim();
  form.customerAddress = next;
  // Keep the delivery stage in sync while it still contains the CRM-derived
  // address. Once an operator edits that stage directly, it becomes an
  // intentional override and is left untouched.
  const nextDelivery = deliveryRecipientSummary(next, form.customerContact, form.customerPhone);
  if (!currentDelivery || !previousAutofill || currentDelivery === previousAutofill) form.deliveryInfo.address = nextDelivery;
  crmCustomerAutofill.address = nextDelivery;
}

function handleCustomerContactInput(field, value) {
  const deliveryField = field === "customerPhone" ? "phone" : "consignee";
  const next = String(value || "").trim();
  const currentAddress = String(form.deliveryInfo?.address || "").trim();
  const previousAddress = String(crmCustomerAutofill.address || "").trim();
  form[field] = next;
  form.deliveryInfo[deliveryField] = next;
  crmCustomerAutofill[deliveryField] = next;
  const nextAddress = deliveryRecipientSummary(form.customerAddress, form.customerContact, form.customerPhone);
  if (!currentAddress || !previousAddress || currentAddress === previousAddress) form.deliveryInfo.address = nextAddress;
  crmCustomerAutofill.address = nextAddress;
}

function handleCrmCustomerSelect(customer) {
  const selected = applyCrmCustomerRecord(customer);
  if (selected) void loadCrmCustomerDetail(selected);
  else {
    crmCustomerDetailRequestSequence.value += 1;
    crmCustomerDetailLoading.value = false;
  }
}

const crmContractOptions = computed(() => crmContracts.value.map((contract) => ({
  value: String(contract?.id || contract?.contractId || "").trim(),
  label: crmContractLabel(contract),
})).filter((option) => option.value));

const selectedCrmContract = computed(() => crmContracts.value.find((item) => String(item?.id || item?.contractId || "") === String(selectedCrmContractId.value)) || null);

function hydrateCrmContractSelection(contract) {
  if (!contract || typeof contract !== "object") return;
  form.contractNo = String(contract.contractNo || contract.no || "").trim();
  form.contract = String(contract.contractNo || contract.name || "").trim();
  if (String(contract.contractType || contract.type || "").trim()) {
    form.contractType = String(contract.contractType || contract.type).includes("非标") || String(contract.contractType || contract.type) === "nonstandard" ? "nonstandard" : "standard";
  }
  if (form.contractType === "standard") {
    const contractCompany = crmSigningCompanyFromContract(contract);
    const projectCompany = crmSigningCompanyFromProject(selectedCrmProject.value);
    applyCrmSigningCompany(contractCompany || projectCompany, {
      fallbackToFirst: true,
      sourceLabel: contractCompany ? "CRM 合同" : "CRM 商机",
    });
  } else {
    selectedCrmCompanyEntityId.value = "";
    form.signingUnit = "";
    crmSigningUnitMatchError.value = "";
  }
  form.proposedSignDate = dateOnly(contract.proposedSignDate || contract.signingDate || contract.contractSigningDate) || form.proposedSignDate;
  form.paymentTerms = String(contract.paymentTerms || contract.paymentTerm || "").trim();
  if (contract.paymentPlan && typeof contract.paymentPlan === "object") form.paymentPlan = { ...form.paymentPlan, ...contract.paymentPlan };
  if (contract.deliveryInfo && typeof contract.deliveryInfo === "object") form.deliveryInfo = { ...form.deliveryInfo, ...contract.deliveryInfo };
  if (contract.deliveryDate) form.deliveryDate = dateOnly(contract.deliveryDate);
  if (contract.customerContact) form.customerContact = String(contract.customerContact);
  if (contract.customerPhone) form.customerPhone = String(contract.customerPhone);
  if (contract.customerAddress) {
    form.customerAddress = String(contract.customerAddress);
    form.deliveryInfo.address = form.deliveryInfo.address || form.customerAddress;
  }
  if (contract.clauses && typeof contract.clauses === "object") form.clauses = { ...form.clauses, ...contract.clauses };
  if (Array.isArray(contract.attachments)) form.contractAttachmentsText = contract.attachments.join("\n");
  initializeExternalContractDefaults();
}

function openCrmProjectPicker() {
  crmProjectPickerOpen.value = true;
  if (!crmProjects.value.length && !crmProjectLoading.value) loadCrmProjects({ reset: true });
  const selectedIndex = filteredCrmProjects.value.findIndex((item) => crmProjectId(item) === String(selectedCrmProjectId.value));
  crmHighlightedIndex.value = Math.max(0, selectedIndex);
  nextTick(updateCrmProjectOptionsPosition);
}

async function closeCrmProjectPicker({ restoreFocus = false } = {}) {
  crmProjectPickerOpen.value = false;
  crmProjectOptionsStyle.value = {};
  if (restoreFocus && !customerBusinessInfoContextLocked.value) {
    await nextTick();
    crmProjectInputRef.value?.focus?.({ preventScroll: true });
  }
}

function handleCrmProjectQuery(event) {
  const value = event.target.value;
  if (selectedCrmProjectId.value) resetCrmProjectSelection();
  crmProjectQuery.value = value;
  crmHighlightedIndex.value = 0;
  crmProjectPickerOpen.value = true;
  window.clearTimeout(crmProjectSearchTimer);
  crmProjectSearchTimer = window.setTimeout(() => loadCrmProjects({ reset: true }), 260);
}

function handleCrmProjectOptionsScroll(event) {
  const element = event.currentTarget;
  if (element.scrollTop + element.clientHeight >= element.scrollHeight - 36 && crmProjectHasNext.value && !crmProjectLoading.value) {
    loadCrmProjects({ page: crmProjectPage.value + 1 });
  }
}

async function chooseCrmProject(project) {
  if (!project) return;
  const projectId = crmProjectId(project);
  if (!projectId) return;
  selectedCrmProjectId.value = projectId;
  crmProjectQuery.value = project.name || projectId;
  closeCrmProjectPicker({ restoreFocus: true });
  await selectCrmProject();
}

function clearCrmProject() {
  resetCrmProjectSelection();
  crmProjectQuery.value = "";
  crmProjectPickerOpen.value = true;
  crmHighlightedIndex.value = 0;
  loadCrmProjects({ reset: true });
  nextTick(() => {
    updateCrmProjectOptionsPosition();
    crmProjectInputRef.value?.focus?.({ preventScroll: true });
  });
}

function handleCrmProjectKeydown(event) {
  const rows = filteredCrmProjects.value;
  if (event.key === "ArrowDown") {
    event.preventDefault();
    if (!crmProjectPickerOpen.value) openCrmProjectPicker();
    else if (rows.length) crmHighlightedIndex.value = (crmHighlightedIndex.value + 1) % rows.length;
  } else if (event.key === "ArrowUp") {
    event.preventDefault();
    if (!crmProjectPickerOpen.value) openCrmProjectPicker();
    else if (rows.length) crmHighlightedIndex.value = (crmHighlightedIndex.value - 1 + rows.length) % rows.length;
  } else if (event.key === "Enter" && crmProjectPickerOpen.value) {
    event.preventDefault();
    chooseCrmProject(rows[crmHighlightedIndex.value]);
  } else if (event.key === "Escape" && crmProjectPickerOpen.value) {
    event.preventDefault();
    event.stopPropagation();
    closeCrmProjectPicker({ restoreFocus: true });
  }
}

function handleDocumentPointerDown(event) {
  if (crmProjectPickerOpen.value && !crmProjectPickerRoot.value?.contains(event.target) && !event.target.closest?.(".crm-project-options")) closeCrmProjectPicker();
  if (productCodePickerOpen.value && !productCodePicker.value?.contains(event.target) && !event.target.closest?.(".product-code-picker-anchor")) closeProductCodePicker();
}

function stopCrmProductTableDrag() {
  const state = crmProductTableDrag;
  if (!state.element) return;
  state.element.classList.remove("is-dragging");
  state.element.releasePointerCapture?.(state.pointerId);
  state.element = null;
  state.pointerId = null;
}

function handleCrmProductTablePointerMove(event) {
  const state = crmProductTableDrag;
  if (!state.element || state.pointerId !== event.pointerId) return;
  state.element.scrollLeft = state.scrollLeft - (event.clientX - state.startX);
}

function handleCrmProductTablePointerUp(event) {
  if (crmProductTableDrag.pointerId === event.pointerId) stopCrmProductTableDrag();
}

function startCrmProductTableDrag(event) {
  if (event.button !== 0 || event.target.closest("input, button, label, select, textarea, a")) return;
  const state = crmProductTableDrag;
  state.element = event.currentTarget;
  state.pointerId = event.pointerId;
  state.startX = event.clientX;
  state.scrollLeft = state.element.scrollLeft;
  state.element.classList.add("is-dragging");
  state.element.setPointerCapture?.(event.pointerId);
}

function removeProduct(index) {
  if (productCodePickerOpen.value) closeProductCodePicker();
  if (isInternalOrder.value) {
    if (internalForm.products[index]) internalForm.products.splice(index, 1);
    return;
  }
  if (orderSource.value === "manual" && form.products[index]) form.products.splice(index, 1);
}

function addManualProduct() {
  if (orderSource.value !== "manual") return;
  productCatalogTarget.value = "manual";
  productCatalogOpen.value = true;
}

function addInternalProduct() {
  if (!isInternalOrder.value) return;
  productCatalogTarget.value = "internal";
  productCatalogOpen.value = true;
}

function productCatalogIdentity(item) {
  return String(item?.id || item?.productId || item?.itemId || catalogCode(item) || "").trim();
}

function catalogCode(item) {
  return String(item?.kingdeeCode || item?.productCode || item?.code || item?.itemCode || "").trim();
}

function catalogProductId(item) {
  return String(item?.id || item?.productId || item?.itemId || "").trim();
}

function catalogName(item) {
  return String(item?.label || item?.name || item?.productName || "未命名产品").trim();
}

function catalogSpecification(item) {
  return String(item?.product_model || item?.spec_text || item?.model || item?.specification || "").trim();
}

function catalogUnit(item) {
  return String(item?.quantity_unit || item?.unit || item?.quantityUnit || "").trim();
}

function catalogA1Price(item) {
  const raw = item?.unit_price
    ?? item?.unitPrice
    ?? item?.factoryPrice
    ?? item?.factory_price
    ?? item?.priceInfo?.a1Approved
    ?? item?.priceInfo?.a1Auto
    ?? 0;
  const value = Number(raw);
  return Number.isFinite(value) && value >= 0 ? value : 0;
}

function catalogUnitPrice(item) {
  const raw = item?.salesperson_price
    ?? item?.salespersonPrice
    ?? item?.priceInfo?.salespersonAuto;
  if (raw === null || raw === undefined || String(raw).trim() === "") return catalogA1Price(item);
  const value = Number(raw);
  return Number.isFinite(value) && value >= 0 ? value : catalogA1Price(item);
}

function catalogCostPrice(item) {
  const raw = item?.cost_price
    ?? item?.costPrice
    ?? item?.priceInfo?.costPrice;
  const value = Number(raw);
  return Number.isFinite(value) && value >= 0 ? value : catalogA1Price(item);
}

const internalCatalogProductIdentities = computed(() => internalForm.products.flatMap((product) => [
  String(product?.productId || "").trim(),
  String(product?.productCode || "").trim(),
]).filter(Boolean));

const manualCatalogProductIdentities = computed(() => form.products.flatMap((product) => [
  String(product?.productId || "").trim(),
  String(product?.productCode || "").trim(),
]).filter(Boolean));

const existingCatalogProductIdentities = computed(() => (
  productCatalogTarget.value === "manual"
    ? manualCatalogProductIdentities.value
    : internalCatalogProductIdentities.value
));

function catalogSnapshotFromItem(item) {
  const productId = catalogProductId(item);
  const kingdeeCode = catalogCode(item);
  const model = catalogSpecification(item);
  return {
    productId,
    kingdeeCode,
    name: catalogName(item),
    abbr: String(item?.abbr || item?.shortName || "").trim(),
    brand: String(item?.brand || item?.product_brand || "").trim(),
    model,
    unit: catalogUnit(item),
    productDomain: String(item?.productDomain || item?.product_domain || "").trim(),
    categoryA: String(item?.categoryA || item?.category_a || "").trim(),
    categoryB: String(item?.categoryB || item?.category_b || "").trim(),
    lifecycle: String(item?.lifecycle || "").trim(),
    unitPrice: catalogUnitPrice(item),
    a1Price: catalogA1Price(item),
    salespersonPrice: catalogUnitPrice(item),
    standardLeadDays: positiveLeadDays(item?.standardLeadDays || item?.standard_lead_days),
    archiveUpdatedAt: String(item?.archiveUpdatedAt || item?.archive_updated_at || "").trim(),
  };
}

function manualProductFromCatalog(item, quantity = 1) {
  const catalogSnapshot = catalogSnapshotFromItem(item);
  const catalogCost = catalogCostPrice(item);
  const customized = item?.customized === true || item?.customized === "yes"
    ? "yes"
    : item?.customized === false || item?.customized === "no"
      ? "no"
      : "";
  return {
    ...emptyManualProduct(),
    productId: catalogSnapshot.productId,
    productCode: catalogSnapshot.kingdeeCode,
    name: catalogSnapshot.name,
    specification: catalogSnapshot.model,
    unit: catalogSnapshot.unit,
    quantity: Math.max(1, Math.floor(Number(quantity) || 1)),
    dueDate: String(item?.dueDate || item?.deliveryDate || "").slice(0, 10),
    brandModel: [catalogSnapshot.brand, catalogSnapshot.model].filter(Boolean).join(" / "),
    unitPrice: catalogSnapshot.unitPrice,
    costPrice: catalogCost,
    taxRate: Number(item?.taxRate ?? 13) || 13,
    standardLeadDays: productStandardLeadDays({
      standardLeadDays: catalogSnapshot.standardLeadDays,
      productCode: catalogSnapshot.kingdeeCode,
    }),
    productType: String(item?.productType || item?.product_type || "standard").trim(),
    makeBuy: String(item?.makeBuy || item?.ownership || "").trim(),
    customized,
    customRequirements: {
      productCatalogProduct: item,
      catalogSnapshot,
    },
  };
}

function internalProductFromCatalog(item, quantity = 1) {
  const catalogSnapshot = catalogSnapshotFromItem(item);
  const factoryPrice = catalogSnapshot.a1Price;
  const catalogCost = catalogCostPrice(item);
  const normalizedQuantity = Math.max(1, Math.floor(Number(quantity) || 1));
  return {
    ...emptyInternalProduct(),
    productId: catalogSnapshot.productId,
    productCode: catalogSnapshot.kingdeeCode,
    name: catalogSnapshot.name,
    specification: catalogSnapshot.model,
    unit: catalogSnapshot.unit,
    factoryPrice,
    quantity: normalizedQuantity,
    costPrice: catalogCost > 0 ? catalogCost : factoryPrice,
    dueDate: String(item?.dueDate || item?.deliveryDate || "").slice(0, 10),
    processHours: item?.processHours && typeof item.processHours === "object" ? { ...item.processHours } : {},
    customRequirements: {
      productCatalogProduct: item,
      catalogSnapshot,
      brandModel: [catalogSnapshot.brand, catalogSnapshot.model].filter(Boolean).join(" / "),
    },
  };
}

function sameCatalogProduct(left, right) {
  const leftIdentities = new Set([
    String(left?.productId || "").trim(),
    String(left?.productCode || "").trim(),
  ].filter(Boolean));
  return [
    String(right?.productId || "").trim(),
    String(right?.productCode || "").trim(),
  ].some((identity) => identity && leftIdentities.has(identity));
}

function addManualCatalogProducts(selections) {
  if (orderSource.value !== "manual" || !Array.isArray(selections)) return;
  selections.forEach((selection) => {
    const item = selection?.item;
    if (!item) return;
    const incoming = manualProductFromCatalog(item, selection.quantity);
    const existing = form.products.find((product) => sameCatalogProduct(product, incoming));
    if (existing) {
      existing.quantity = Math.max(0, Number(existing.quantity) || 0) + incoming.quantity;
      return;
    }
    form.products.push(incoming);
  });
  productCatalogOpen.value = false;
}

function addInternalCatalogProducts(selections) {
  if (!isInternalOrder.value || !Array.isArray(selections)) return;
  selections.forEach((selection) => {
    const item = selection?.item;
    if (!item) return;
    const incoming = internalProductFromCatalog(item, selection.quantity);
    const existing = internalForm.products.find((product) => sameCatalogProduct(product, incoming));
    if (existing) {
      existing.quantity = Math.max(0, Number(existing.quantity) || 0) + incoming.quantity;
      return;
    }
    internalForm.products.push(incoming);
  });
  productCatalogOpen.value = false;
}

function addCatalogProducts(selections) {
  if (productCatalogTarget.value === "manual") {
    addManualCatalogProducts(selections);
    return;
  }
  addInternalCatalogProducts(selections);
}

function productPickerRows(mode = productCodePickerMode.value) {
  return mode === "internal" ? internalForm.products : form.products;
}

function productPickerAllowed(mode = productCodePickerMode.value) {
  return mode === "internal" || orderSource.value === "manual";
}

function closeProductCodePicker() {
  productCodePickerOpen.value = false;
  productCodePickerRow.value = null;
  productCodeAnchor.value = null;
  productCodePickerMode.value = "external";
  productCodeOptionsStyle.value = {};
  productCodeHighlightedIndex.value = 0;
}

function openProductCodePicker(rowIndex, event, mode = isInternalOrder.value ? "internal" : "external") {
  if (!productPickerAllowed(mode)) return;
  const rows = productPickerRows(mode);
  if (!rows[rowIndex]) return;
  productCodePickerMode.value = mode;
  productCodePickerRow.value = rowIndex;
  productCodeAnchor.value = event?.currentTarget || event?.target || null;
  productCodeQuery.value = String(rows[rowIndex]?.productCode || "");
  productCodePickerOpen.value = true;
  productCodeHighlightedIndex.value = 0;
  if (productCodeLoadedQuery !== productCodeQuery.value.trim() || !productCodeItems.value.length) {
    loadProductCodeCatalog({ reset: true });
  }
  nextTick(updateProductCodeOptionsPosition);
}

function handleProductCodeQuery(rowIndex, event, mode = isInternalOrder.value ? "internal" : "external") {
  if (!productPickerAllowed(mode)) return;
  const rows = productPickerRows(mode);
  if (!rows[rowIndex]) return;
  const value = String(event.target.value || "");
  productCodePickerMode.value = mode;
  rows[rowIndex].productCode = value;
  productCodePickerRow.value = rowIndex;
  productCodeAnchor.value = event.currentTarget || event.target;
  productCodeQuery.value = value;
  productCodePickerOpen.value = true;
  productCodeHighlightedIndex.value = 0;
  window.clearTimeout(productCodeSearchTimer);
  productCodeSearchTimer = window.setTimeout(() => loadProductCodeCatalog({ reset: true }), 240);
  nextTick(updateProductCodeOptionsPosition);
}

function handleProductCodeKeydown(event) {
  if (event.key === "Escape") {
    closeProductCodePicker();
    return;
  }
  if (!productCodePickerOpen.value) return;
  const rows = productCodeItems.value;
  if (event.key === "ArrowDown" && rows.length) {
    event.preventDefault();
    productCodeHighlightedIndex.value = (productCodeHighlightedIndex.value + 1) % rows.length;
  } else if (event.key === "ArrowUp" && rows.length) {
    event.preventDefault();
    productCodeHighlightedIndex.value = (productCodeHighlightedIndex.value - 1 + rows.length) % rows.length;
  } else if (event.key === "Enter" && rows.length) {
    event.preventDefault();
    selectCatalogProduct(rows[productCodeHighlightedIndex.value], productCodePickerRow.value);
  }
}

function selectCatalogProduct(item, rowIndex = productCodePickerRow.value, mode = productCodePickerMode.value) {
  const rows = productPickerRows(mode);
  if (!item || rowIndex === null || rowIndex === undefined || !rows[rowIndex]) return;
  const code = catalogCode(item);
  const model = catalogSpecification(item);
  const brand = String(item?.product_brand || "").trim();
  const target = rows[rowIndex];
  const base = {
    productId: catalogProductId(item),
    productCode: code,
    name: catalogName(item),
    specification: model,
    unit: catalogUnit(item),
    brandModel: [brand, model].filter(Boolean).join(" / "),
    customRequirements: {
      ...(target.customRequirements || {}),
      productCatalogProduct: item,
    },
  };
  if (mode === "internal") {
    Object.assign(target, internalProductFromCatalog(item, target.quantity || 1));
  } else {
    Object.assign(target, {
      ...base,
      unitPrice: catalogUnitPrice(item),
      costPrice: catalogCostPrice(item),
      taxRate: Number(item?.taxRate ?? 13) || 13,
      productType: String(item?.productType || "standard"),
      makeBuy: String(item?.makeBuy || item?.ownership || target.makeBuy || ""),
      customized: item?.customized === true || item?.customized === "yes" ? "yes" : item?.customized === false || item?.customized === "no" ? "no" : target.customized,
      customRequirements: {
        ...(target.customRequirements || {}),
        productCatalogProduct: item,
      },
    });
    syncDeliveryDateFromProducts();
  }
  productCodeQuery.value = code;
  closeProductCodePicker();
}

function handleProductCodeBlur(rowIndex, mode = productCodePickerMode.value) {
  window.setTimeout(async () => {
    if (!productCodePickerOpen.value || productCodePickerRow.value !== rowIndex || productCodePickerMode.value !== mode) return;
    const rows = productPickerRows(mode);
    const entered = String(rows[rowIndex]?.productCode || "").trim().toLowerCase();
    let exact = productCodeItems.value.find((item) => [catalogCode(item), catalogName(item)].some((value) => String(value || "").trim().toLowerCase() === entered));
    // A paste followed immediately by blur can beat the debounce timer. Finish
    // that exact-code request before deciding whether to close the picker.
    if (!exact && entered && productCodeLoadedQuery !== productCodeQuery.value.trim()) {
      await loadProductCodeCatalog({ reset: true });
      if (!productCodePickerOpen.value || productCodePickerRow.value !== rowIndex) return;
      exact = productCodeItems.value.find((item) => [catalogCode(item), catalogName(item)].some((value) => String(value || "").trim().toLowerCase() === entered));
    }
    if (exact) selectCatalogProduct(exact, rowIndex, mode);
    else closeProductCodePicker();
  }, 150);
}

function handleProductCodeOptionsScroll(event) {
  const element = event.currentTarget;
  if (element.scrollTop + element.clientHeight >= element.scrollHeight - 36 && productCodeHasNext.value && !productCodeLoading.value) {
    loadProductCodeCatalog({ page: productCodePage.value + 1 });
  }
}

async function loadProductCodeCatalog({ reset = false, page = 1 } = {}) {
  if (productCodeLoading.value && !reset) return;
  const sequence = productCodeRequestSequence.value + 1;
  productCodeRequestSequence.value = sequence;
  const nextPage = reset ? 1 : page;
  const query = productCodeQuery.value.trim();
  productCodeLoading.value = true;
  try {
    const response = await productionOrderApi.productCatalog({
      q: query,
      page: nextPage,
      pageSize: 20,
    });
    if (sequence !== productCodeRequestSequence.value || productCodeQuery.value.trim() !== query) return;
    const incoming = response.items || [];
    if (reset) productCodeItems.value = incoming;
    else {
      const existingIds = new Set(productCodeItems.value.map(productCatalogIdentity));
      productCodeItems.value = [...productCodeItems.value, ...incoming.filter((item) => !existingIds.has(productCatalogIdentity(item)))];
    }
    productCodeLoadedQuery = query;
    productCodePage.value = Number(response.page || nextPage);
    productCodeTotal.value = Number(response.total || productCodeItems.value.length);
    productCodeHasNext.value = productCodePage.value * Number(response.pageSize || 20) < productCodeTotal.value;
    nextTick(updateProductCodeOptionsPosition);
  } catch (reason) {
    if (sequence === productCodeRequestSequence.value) error.value = reason instanceof Error ? reason.message : "产品库读取失败";
  } finally {
    if (sequence === productCodeRequestSequence.value) productCodeLoading.value = false;
  }
}
function crmSolutionProductId(item) {
  return String(item?.id || item?.itemId || item?.productItemId || "").trim();
}

function crmProjectId(item) {
  return String(item?.id || item?.opportunityId || item?.opportunity_id || "").trim();
}
function crmSolutionProductName(item) {
  return String(item?.productName || item?.label || item?.productAbbr || item?.abbr || item?.kingdeeCode || "未命名产品");
}
function crmSolutionProductUnit(item) {
  return String(item?.quantityUnit || item?.unit || "件");
}
function crmContractLabel(item) {
  const contractNo = String(item?.contractNo || "").trim();
  const name = String(item?.name || "").trim();
  return [contractNo, name].filter(Boolean).join(" · ") || "未命名合同";
}
function buildCrmContractSnapshot(contract) {
  return {
    source: "crm",
    contractId: String(contract?.id || contract?.contractId || ""),
    opportunityId: String(contract?.opportunityId || selectedCrmProjectId.value || ""),
    contractNo: String(contract?.contractNo || ""),
    name: String(contract?.name || selectedCrmProject.value?.name || ""),
    status: String(contract?.status || ""),
    contractType: String(contract?.contractType || ""),
    sellerName: String(contract?.sellerName || contract?.signingCompany || ""),
    signingCompany: String(contract?.signingCompany || contract?.sellerName || ""),
    ourAmount: Number(contract?.ourAmount ?? contract?.contractAmount ?? 0),
    totalAmount: Number(contract?.totalAmount ?? contract?.projectTotalAmount ?? 0),
    signingDate: dateOnly(contract?.signingDate || contract?.contractSigningDate),
    snapshotAt: new Date().toISOString(),
  };
}
function dateOnly(value) {
  return value ? String(value).slice(0, 10) : "";
}
function buildCrmProjectSnapshot(project) {
  const projectCustomer = crmCustomerFromProject(project) || selectedCrmCustomer.value;
  return {
    source: "crm",
    opportunityId: String(project?.id || project?.opportunityId || project?.opportunity_id || ""),
    opportunityName: String(project?.name || ""),
    customerId: String(project?.customerId || project?.crmCustomerId || project?.customer_id || projectCustomer?.id || ""),
    customerName: String(project?.customerName || project?.customer_name || project?.crmCustomerName || (typeof project?.customer === "string" ? project.customer : "") || projectCustomer?.name || ""),
    stage: String(project?.stage || ""),
    status: String(project?.status || ""),
    ownerId: String(project?.ownerUserId || project?.ownerId || ""),
    owner: String(project?.owner || ""),
    signingCompany: crmSigningCompanyFromProject(project),
    amount: Number(project?.amount || 0),
    totalAmount: Number(project?.totalAmount || project?.amount || 0),
    expectedCloseDate: dateOnly(project?.expectedCloseDate),
    contractSigningDate: dateOnly(project?.contractSigningDate),
    expectedCompletionStartDate: dateOnly(project?.expectedCompletionStartDate),
    expectedCompletionEndDate: dateOnly(project?.expectedCompletionEndDate),
    snapshotAt: new Date().toISOString(),
  };
}
function buildCrmSolutionProductSnapshot(item, orderedQuantity) {
  const productCode = String(item?.productCode || item?.kingdeeCode || "");
  return {
    source: "crm",
    itemId: crmSolutionProductId(item),
    opportunityId: String(item?.opportunityId || selectedCrmProjectId.value || ""),
    productId: String(item?.productId || ""),
    productKey: String(item?.productKey || ""),
    solutionId: String(item?.solutionId || ""),
    productCode,
    label: crmSolutionProductName(item),
    brand: String(item?.brand || ""),
    model: String(item?.productModel || item?.model || ""),
    abbr: String(item?.productAbbr || item?.abbr || ""),
    kingdeeCode: String(item?.kingdeeCode || productCode || ""),
    categoryA: String(item?.categoryA || ""),
    categoryB: String(item?.categoryB || ""),
    productThumb: String(item?.productThumb || ""),
    isEliminated: Boolean(item?.isEliminated),
    unit: crmSolutionProductUnit(item),
    unitPrice: Number(item?.salespersonPrice ?? item?.unitPrice ?? 0),
    quantity: Number(item?.quantity || 0),
    dueDate: dateOnly(item?.dueDate || item?.deliveryDate || item?.requiredDate),
    shippingMethod: String(item?.shippingMethod || item?.deliveryMethod || ""),
    labelContent: String(item?.labelContent || item?.label || ""),
    brandModel: String(item?.brandModel || [item?.brand, item?.model].filter(Boolean).join(" / ") || ""),
    customContent: String(item?.customContent || item?.customizedContent || ""),
    orderedQuantity: Number(orderedQuantity || 0),
    snapshotAt: new Date().toISOString(),
  };
}

function crmSolutionProductSnapshot(item) {
  return item?.crmSolutionProductSnapshot
    || item?.crmProductSnapshot
    || item?.customRequirements?.crmSolutionProduct
    || item?.customRequirements?.crmProjectProduct
    || {};
}
function setOrderSource(next) {
  if (customerBusinessInfoContextLocked.value && next !== orderSource.value) return;
  if (!["manual", "crm_project", "internal"].includes(next) || next === orderSource.value) {
    if (next === "internal") loadInternalResources();
    return;
  }
  markDraftTouched();
  const previousSource = orderSource.value;
  saveExternalSourceDraft(previousSource);
  closeProductCodePicker();
  productCatalogOpen.value = false;
  orderSource.value = next;
  if (next === "manual" || next === "crm_project") bindCrmOpportunity.value = next === "crm_project";
  if (next === "internal") {
    // Keep the internal draft isolated from the external/CRM form.  Switching
    // tabs must never carry a customer or CRM product snapshot into an
    // internal order payload.
    closeCrmProjectPicker();
    crmProjectQuery.value = "";
    resetCrmProjectSelection();
    loadInternalResources();
  } else if (next === "crm_project") {
    closeCrmProjectPicker();
    const restored = restoreExternalSourceDraft("crm_project");
    if (!restored) {
      resetCrmProjectSelection();
      crmProjectQuery.value = "";
      Object.assign(form, {
        totalAmount: 0,
        customerName: "",
        projectName: "",
        sales: "",
        createdBy: "",
        orderType: "",
        warrantyPeriod: "",
        packagingMethod: "",
        products: [],
      });
    }
    if (!crmProjects.value.length) loadCrmProjects({ reset: true });
    loadCrmCompanyEntities();
  } else {
    closeCrmProjectPicker();
    const restored = restoreExternalSourceDraft("manual");
    if (!restored) {
      resetCrmProjectSelection();
      initializeExternalContractDefaults();
    }
    loadCrmCompanyEntities();
  }
}

function setOrderCategory(next) {
  if (next === "internal") {
    setOrderSource("internal");
    return;
  }
  if (next === "sales") setOrderSource(bindCrmOpportunity.value ? "crm_project" : "manual");
}

function setOpportunityBinding(shouldBind) {
  if (customerBusinessInfoContextLocked.value) return;
  const nextValue = Boolean(shouldBind);
  bindCrmOpportunity.value = nextValue;
  setOrderSource(nextValue ? "crm_project" : "manual");
}

function handleOrderSourceKeydown(event) {
  const direction = ["ArrowRight", "ArrowDown"].includes(event.key)
    ? 1
    : ["ArrowLeft", "ArrowUp"].includes(event.key)
      ? -1
      : 0;
  const sourceIds = ["sales", "internal"];
  let targetIndex = -1;
  const currentIndex = Math.max(0, sourceIds.indexOf(orderCategory.value));
  if (event.key === "Home") targetIndex = 0;
  else if (event.key === "End") targetIndex = sourceIds.length - 1;
  else if (direction) targetIndex = (currentIndex + direction + sourceIds.length) % sourceIds.length;
  if (targetIndex < 0) return;
  event.preventDefault();
  const targetId = sourceIds[targetIndex];
  const tablist = event.currentTarget?.closest("[role='tablist']");
  setOrderCategory(targetId);
  nextTick(() => tablist?.querySelector(`[data-order-source-tab="${targetId}"]`)?.focus({ preventScroll: true }));
}
async function loadCrmContracts(opportunityId) {
  const targetId = String(opportunityId || "");
  if (!targetId) return;
  crmContractLoading.value = true;
  crmContracts.value = [];
  selectedCrmContractId.value = "";
  try {
    const response = await productionOrderApi.crmOpportunityContracts(targetId);
    if (String(selectedCrmProjectId.value) !== targetId) return;
    crmContracts.value = response.items || response.contracts || [];
  } catch (reason) {
    if (String(selectedCrmProjectId.value) === targetId) {
      crmError.value = reason instanceof Error ? `${reason.message}，仍可不绑定合同` : "项目合同读取失败，仍可不绑定合同";
    }
  } finally {
    if (String(selectedCrmProjectId.value) === targetId) crmContractLoading.value = false;
  }
}
async function loadCrmProjects({ reset = false, page = 1 } = {}) {
  if (crmProjectLoading.value && !reset) return;
  const sequence = crmProjectRequestSequence.value + 1;
  crmProjectRequestSequence.value = sequence;
  const nextPage = reset ? 1 : page;
  crmProjectLoading.value = true;
  crmError.value = "";
  try {
    const response = await productionOrderApi.crmOpportunities({
      view: "list-lite",
      q: crmProjectQuery.value.trim(),
      page: nextPage,
      pageSize: 20,
    });
    if (sequence !== crmProjectRequestSequence.value) return;
    const incoming = (response.items || response.results || []).filter((item) => crmProjectId(item));
    if (reset) {
      crmProjects.value = incoming;
    } else {
      const existingIds = new Set(crmProjects.value.map(crmProjectId));
      crmProjects.value = [...crmProjects.value, ...incoming.filter((item) => {
        const id = crmProjectId(item);
        return id && !existingIds.has(id);
      })];
    }
    crmProjectPage.value = Number(response.page || nextPage);
    crmProjectHasNext.value = Boolean(response.hasNext ?? (crmProjectPage.value < Number(response.totalPages || crmProjectPage.value)));
  } catch (reason) {
    if (sequence === crmProjectRequestSequence.value) crmError.value = reason instanceof Error ? reason.message : "CRM商机读取失败";
  } finally {
    if (sequence === crmProjectRequestSequence.value) crmProjectLoading.value = false;
  }
}
async function selectCrmProject() {
  crmError.value = "";
  selectedCrmCustomer.value = null;
  crmProducts.value = [];
  crmContracts.value = [];
  crmContractLoading.value = false;
  selectedCrmContractId.value = "";
  crmOpportunityControl.value = null;
  resetExternalContractDraft();
  form.products = [];
  if (!selectedCrmProjectId.value) {
    selectedCrmProject.value = null;
    selectedCrmCustomer.value = null;
    return;
  }
  const targetProjectId = String(selectedCrmProjectId.value);
  crmProductLoading.value = true;
  try {
    const listProject = crmProjects.value.find((item) => crmProjectId(item) === targetProjectId) || {};
    const [detailResponse, productResponse, controlResponse] = await Promise.all([
      productionOrderApi.crmOpportunity(targetProjectId),
      productionOrderApi.crmOpportunitySolutionProducts(targetProjectId),
      productionOrderApi.crmOpportunityControl(targetProjectId),
      loadCrmCompanyEntities(),
    ]);
    if (String(selectedCrmProjectId.value) !== targetProjectId) return;
    selectedCrmProject.value = detailResponse.item || detailResponse.opportunity || detailResponse || listProject;
    crmProjectQuery.value = selectedCrmProject.value.name || listProject.name || selectedCrmProjectId.value;
    const projectCustomer = applyCrmCustomerRecord(crmCustomerFromProject(selectedCrmProject.value), { overwriteDelivery: true });
    if (projectCustomer) await loadCrmCustomerDetail(projectCustomer, { overwriteDelivery: true });
    form.projectName = String(selectedCrmProject.value.name || "");
    form.sales = String(selectedCrmProject.value.owner || "");
    form.orderType = "销售订单";
    form.deliveryDate = dateOnly(selectedCrmProject.value.expectedCompletionEndDate || selectedCrmProject.value.deliveryDate || "");
    form.deliveryInfo.date = form.deliveryDate;
    applyCrmSigningCompany(crmSigningCompanyFromProject(selectedCrmProject.value), {
      fallbackToFirst: true,
      sourceLabel: "CRM 商机",
    });
    initializeExternalContractDefaults();
    crmOpportunityControl.value = controlResponse.item || null;
    if (!selectedCrmCustomer.value) crmError.value = "当前 CRM 商机未绑定客户，不能创建订单";
    loadCrmContracts(targetProjectId);
    crmProducts.value = productResponse.items || productResponse.products || [];
    form.products = crmProducts.value.map((item) => {
      const id = crmSolutionProductId(item);
      const unit = crmSolutionProductUnit(item);
      const referenceQuantity = Number(item.quantity || 0);
      const snapshot = buildCrmSolutionProductSnapshot(item, referenceQuantity);
      return {
        productCode: String(item.productCode || item.kingdeeCode || ""),
        name: crmSolutionProductName(item),
        specification: [item.brand, item.productModel || item.model].filter(Boolean).join(" / "),
        productType: String(item.productType || ""),
        makeBuy: String(item.makeBuy || item.ownership || ""),
        customized: item.customized === true || item.customized === "yes" ? "yes" : item.customized === false || item.customized === "no" ? "no" : "",
        kingdeeCode: String(item.kingdeeCode || ""),
        quantity: referenceQuantity || "",
        unit,
        dueDate: dateOnly(item.dueDate || item.deliveryDate || item.requiredDate),
        shippingMethod: String(item.shippingMethod || item.deliveryMethod || ""),
        labelContent: String(item.labelContent || item.label || ""),
        brandModel: String(item.brandModel || [item.brand, item.model].filter(Boolean).join(" / ") || ""),
        customContent: String(item.customContent || item.customizedContent || ""),
        unitPrice: Number(item.salespersonPrice ?? item.unitPrice ?? 0),
        costPrice: catalogCostPrice(item),
        taxRate: Number(item.taxRate ?? 13) || 13,
        standardLeadDays: productStandardLeadDays(item),
        customFilesText: String(item.customFilesText || ""),
        remark: String(item.remark || ""),
        crmSolutionProductItemId: id,
        crmSolutionProductSnapshot: snapshot,
        productThumb: String(item.productThumb || ""),
        abbr: String(item.productAbbr || item.abbr || ""),
        isEliminated: Boolean(item.isEliminated),
        model: String(item.productModel || item.model || ""),
        imageFailed: false,
        customRequirements: { crmSolutionProduct: snapshot },
      };
    });
    syncDeliveryDateFromProducts();
    if (selectedCrmContract.value) hydrateCrmContractSelection(selectedCrmContract.value);
  } catch (reason) {
    selectedCrmProject.value = null;
    crmError.value = reason instanceof Error ? reason.message : "CRM方案产品读取失败";
  } finally {
    crmProductLoading.value = false;
  }
}
function existingCrmOrderedQuantity(itemId) {
  return Number((crmOpportunityControl.value?.products || []).find((row) => String(row.itemId) === String(itemId))?.orderedQuantity || 0);
}
function overOrderItemsForPayload(payload) {
  if (payload?.orderSource !== "crm_project") return [];
  return (payload.products || []).flatMap((item) => {
    const snapshot = crmSolutionProductSnapshot(item);
    const reference = Number(snapshot.quantity || 0);
    const current = Number(item.quantity || 0);
    const existing = existingCrmOrderedQuantity(snapshot.itemId);
    if (!snapshot.itemId || reference <= 0 || existing + current <= reference) return [];
    return [{ name: item.name || snapshot.label || snapshot.itemId, itemId: snapshot.itemId, reference, existing, current }];
  });
}
function requestCrmProjectLockChange(action) {
  if (!crmOpportunityLockEnabled.value || !selectedCrmProjectId.value || crmLockPending.value) return;
  const locked = crmOpportunityControl.value?.lockStatus === "locked";
  if ((action === "lock" && locked) || (action === "unlock" && !locked)) return;
  crmLockError.value = "";
  crmLockConfirmAction.value = action;
}

function closeCrmProjectLockConfirm() {
  if (crmLockPending.value) return;
  crmLockConfirmAction.value = "";
  crmLockError.value = "";
}

async function confirmCrmProjectLockChange() {
  const action = crmLockConfirmAction.value;
  if (!action || crmLockPending.value || !selectedCrmProjectId.value) return;
  crmLockPending.value = true;
  crmLockError.value = "";
  try {
    const response = action === "lock"
      ? await productionOrderApi.lockCrmOpportunity(selectedCrmProjectId.value)
      : await productionOrderApi.unlockCrmOpportunity(selectedCrmProjectId.value);
    crmOpportunityControl.value = response.item || crmOpportunityControl.value;
    crmLockConfirmAction.value = "";
  } catch (reason) {
    crmLockError.value = reason instanceof Error
      ? reason.message
      : action === "lock" ? "CRM商机锁单失败" : "CRM商机解锁失败";
  } finally {
    crmLockPending.value = false;
  }
}
function makeOrderNo() {
  const now = new Date();
  const stamp = [
    now.getFullYear(),
    String(now.getMonth() + 1).padStart(2, "0"),
    String(now.getDate()).padStart(2, "0"),
    String(now.getHours()).padStart(2, "0"),
    String(now.getMinutes()).padStart(2, "0"),
    String(now.getSeconds()).padStart(2, "0"),
  ].join("");
  return `MJ-${stamp}-${Math.random().toString(36).slice(2, 6).toUpperCase()}`;
}
function productAmount(product) {
  const quantity = Number(product?.quantity || 0);
  const unitPrice = Number(product?.unitPrice || 0);
  return Number.isFinite(quantity) && Number.isFinite(unitPrice) ? quantity * unitPrice : 0;
}
function buildProductPayload(product) {
  const customized = product?.customized === true || product?.customized === "yes" || product?.productType === "custom";
  const productCode = String(product?.productCode || product?.kingdeeCode || "");
  const customRequirements = {
    ...(product?.customRequirements || {}),
    makeBuy: String(product?.makeBuy || ""),
    customized,
    productCode,
    kingdeeCode: productCode,
    dueDate: String(product?.dueDate || ""),
    shippingMethod: String(product?.shippingMethod || ""),
    labelContent: String(product?.labelContent || ""),
    brandModel: String(product?.brandModel || ""),
    customContent: String(product?.customContent || ""),
    taxIncludedUnitPrice: Number(product?.unitPrice || 0),
    taxIncludedAmount: productAmount(product),
    remark: String(product?.remark || ""),
  };
  return {
    ...product,
    productId: String(product?.productId || ""),
    productCode,
    dueDate: String(product?.dueDate || ""),
    productType: product?.productType || (customized ? "custom" : "standard"),
    specification: String(product?.specification || ""),
    remark: String(product?.remark || ""),
    customRequirements,
  };
}

function buildInternalProductPayload(product, index, orderNo) {
  const quantity = Number(product?.quantity || 0);
  const factoryPrice = Number(product?.factoryPrice || 0);
  const costPrice = Number(product?.costPrice || 0);
  const productCode = String(product?.productCode || "").trim();
  // Product-library codes identify the catalog item.  Product numbers identify
  // this order line and must remain unique across orders in the backend.
  const productNo = `${orderNo}-P${String(index + 1).padStart(2, "0")}`;
  const amount = Number.isFinite(quantity) && Number.isFinite(factoryPrice) ? quantity * factoryPrice : 0;
  const costAmount = Number.isFinite(quantity) && Number.isFinite(costPrice) ? quantity * costPrice : 0;
  return {
    productNo,
    productId: String(product?.productId || ""),
    productCode,
    name: String(product?.name || "").trim(),
    specification: String(product?.specification || "").trim(),
    unit: String(product?.unit || "").trim(),
    quantity,
    unitPrice: Number.isFinite(factoryPrice) ? factoryPrice : 0,
    costPrice: Number.isFinite(costPrice) ? costPrice : 0,
    factoryPrice: Number.isFinite(factoryPrice) ? factoryPrice : 0,
    amount: Number(amount.toFixed(2)),
    costAmount: Number(costAmount.toFixed(2)),
    factoryCost: Number(costAmount.toFixed(2)),
    dueDate: String(product?.dueDate || ""),
    productType: "standard",
    processHours: product?.processHours && typeof product.processHours === "object" ? { ...product.processHours } : {},
    customRequirements: {
      ...(product?.customRequirements || {}),
      internalOrder: true,
      factoryPrice: Number.isFinite(factoryPrice) ? factoryPrice : 0,
      costPrice: Number.isFinite(costPrice) ? costPrice : 0,
    },
  };
}

function buildInternalSubmitPayload(orderNo) {
  const title = String(internalForm.projectName || "").trim();
  return {
    orderNo,
    title,
    customer: "内部需求",
    orderType: "internal",
    acceptanceBasis: "internal",
    internalAttribute: String(internalForm.internalAttribute || "").trim(),
    ownerId: String(internalForm.applicantId || "").trim(),
    owner: String(internalForm.applicant || "").trim(),
    applicantId: String(internalForm.applicantId || "").trim(),
    applicant: String(internalForm.applicant || "").trim(),
    note: String(internalForm.note || "").trim(),
    internalNote: String(internalForm.note || "").trim(),
    shipDate: internalShipDate.value,
    urgency: "正常",
    paymentTerms: "",
    totalAmount: Number(internalTotals.value.amount.toFixed(2)),
    costAmount: Number(internalTotals.value.cost.toFixed(2)),
    shippingRequirements: {},
    extra: {
      orderMeta: {
        projectName: title,
        orderType: "internal",
      },
    },
    products: internalForm.products.map((product, index) => buildInternalProductPayload(product, index, orderNo)),
  };
}

function buildSubmitPayload() {
  const orderNo = makeOrderNo();
  if (isInternalOrder.value) return buildInternalSubmitPayload(orderNo);
  const crmCustomer = selectedCrmCustomer.value
    || (orderSource.value === "crm_project" ? crmCustomerFromProject(selectedCrmProject.value) : null);
  const crmCustomerSnapshot = buildCrmCustomerSnapshot(crmCustomer);
  const customerDisplayName = crmCustomerSnapshot.name
    || String(form.customerName || "").trim()
    || (orderSource.value === "crm_project" ? selectedCrmProject.value?.customerName || selectedCrmProject.value?.customer || "CRM客户" : "手工录入");
  const orderMeta = {
    orderDate: String(form.orderDate || ""),
    contract: String(form.contract || "").trim(),
    projectName: String(form.projectName || "").trim(),
    sales: String(form.sales || "").trim(),
    createdBy: String(form.createdBy || "").trim(),
    orderType: String(form.orderType || "").trim(),
    warrantyPeriod: String(form.warrantyPeriod || "").trim(),
    packagingMethod: String(form.packagingMethod || "").trim(),
  };
  const orderProducts = form.products.map((product, index) => ({
    ...buildProductPayload(product),
    productNo: `${orderNo}-P${String(index + 1).padStart(2, "0")}`,
  }));
  const payload = {
    orderNo,
    title: String(form.projectName || "").trim() || (orderSource.value === "crm_project" ? selectedCrmProject.value?.name : "") || "销售生产订单",
    customer: customerDisplayName,
    orderType: "external",
    sales: String(form.sales || "").trim(),
    urgency: "正常",
    // The order aggregate validates this field against `payment_terms`; the
    // richer contract wording is persisted in contractDraft.paymentTerms.
    paymentTerms: normalizedOrderPaymentTerm(),
    shipDate: String(form.deliveryDate || form.deliveryInfo?.date || "").trim(),
    totalAmount: form.totalAmount,
    costAmount: Number(externalTotals.value.cost.toFixed(2)),
    shippingRequirements: buildDeliveryInfoPayload(),
    attachments: attachmentNames(form.orderAttachmentsText),
    extra: { orderMeta },
    products: orderProducts,
  };
  if (crmCustomerSnapshot.id) {
    payload.crmCustomerId = crmCustomerSnapshot.id;
    payload.crmCustomerSnapshot = crmCustomerSnapshot;
    payload.extra.crmCustomer = crmCustomerSnapshot;
  }
  if (orderSource.value !== "crm_project") {
    payload.contractDraft = {
      ...buildContractDraftPayload(orderNo, payload.products),
      crmCustomerId: crmCustomerSnapshot.id,
      crmCustomerSnapshot,
    };
    return payload;
  }
  if (!selectedCrmProject.value) throw new Error("绑定商机的销售订单必须先选择CRM商机");
  const projectSnapshot = buildCrmProjectSnapshot(selectedCrmProject.value);
  if (!projectSnapshot.customerId || !crmCustomerSnapshot.id) throw new Error("绑定商机的销售订单必须关联CRM客户");
  if (projectSnapshot.customerId !== crmCustomerSnapshot.id) throw new Error("CRM商机与客户不一致，请重新选择");
  payload.orderSource = "crm_project";
  payload.crmOpportunityId = projectSnapshot.opportunityId;
  payload.crmProjectSnapshot = projectSnapshot;
  const contractSnapshot = selectedCrmContract.value ? buildCrmContractSnapshot(selectedCrmContract.value) : null;
  if (contractSnapshot) {
    orderMeta.contract = contractSnapshot.contractNo || contractSnapshot.name || orderMeta.contract;
    orderMeta.contractId = contractSnapshot.contractId;
  }
  payload.extra = { orderMeta, crmProject: projectSnapshot, crmCustomer: crmCustomerSnapshot };
  if (contractSnapshot) payload.extra.crmContract = contractSnapshot;
  if (contractSnapshot) payload.crmContractSnapshot = contractSnapshot;
  payload.products = payload.products.map((item, index) => {
    const snapshot = crmSolutionProductSnapshot(item);
    if (!snapshot?.itemId) throw new Error("绑定商机的销售订单必须先带入方案产品");
    const quantity = Number(item.quantity || 0);
    const nextSnapshot = { ...snapshot, orderedQuantity: quantity, snapshotAt: new Date().toISOString() };
    return {
      ...item,
      productNo: payload.orderNo + "-P" + String(index + 1).padStart(2, "0"),
      crmSolutionProductItemId: nextSnapshot.itemId,
      crmSolutionProductSnapshot: nextSnapshot,
      customRequirements: {
        ...(item.customRequirements || {}),
        crmSolutionProduct: nextSnapshot,
        taxIncludedUnitPrice: Number(item.unitPrice || 0),
        taxIncludedAmount: productAmount(item),
      },
    };
  });
  payload.contractDraft = {
    ...buildContractDraftPayload(payload.orderNo, payload.products),
    crmCustomerId: crmCustomerSnapshot.id,
    crmCustomerSnapshot,
    crmProjectSnapshot: projectSnapshot,
  };
  return payload;
}
function validateRequiredFields() {
  validationFocusRequest.value = null;
  if (isInternalOrder.value) {
    if (!String(internalForm.projectName || "").trim()) return validationFailure("请输入内部需求名称", { selector: "[data-ai-field='internal-order-title']" });
    if (!internalAttributeOptions.value.length) return validationFailure("当前没有可用的内部订单属性，请先在业务设置中配置");
    if (!internalAttributeOptions.value.includes(String(internalForm.internalAttribute || "").trim())) return validationFailure("请选择有效的内部订单属性", { selector: "[data-ai-field='internal-order-attribute']" });
    if (!String(internalForm.applicantId || internalForm.applicant || "").trim()) return validationFailure("请选择申请人", { selector: "[data-ai-field='internal-order-applicant'], [data-ai-field='internal-order-applicant-name']" });
    if (!internalForm.products.length) return validationFailure("请至少添加一个产品", { selector: "[data-ai-action='internal-product-catalog.open']" });
    for (const [index, product] of internalForm.products.entries()) {
      const label = `第 ${index + 1} 个产品`;
      const row = `[data-ai-row='internal-product-${index + 1}']`;
      if (!String(product.productId || "").trim() || !String(product.productCode || "").trim()) return validationFailure(`${label}请从产品库选择产品`, { selector: "[data-ai-action='internal-product-catalog.open']" });
      if (!String(product.name || "").trim()) return validationFailure(`${label}缺少产品名称，请重新选择产品库条目`, { selector: `${row} [data-ai-field='internal-product-name']` });
      if (!(Number(product.quantity) > 0)) return validationFailure(`${label}请输入大于 0 的数量`, { selector: `${row} [data-ai-field='internal-product-quantity']` });
      if (!String(product.unit || "").trim()) return validationFailure(`${label}缺少产品单位，请重新选择产品库条目`, { selector: `${row} [data-ai-field='internal-product-unit']` });
      if (!Number.isFinite(Number(product.factoryPrice)) || Number(product.factoryPrice) < 0) return validationFailure(`${label}请输入有效的出厂价`, { selector: `${row} [data-ai-field='internal-product-factory-price']` });
      if (!Number.isFinite(Number(product.costPrice)) || Number(product.costPrice) < 0) return validationFailure(`${label}请输入有效的成本`, { selector: `${row} [data-ai-field='internal-product-cost']` });
      if (!String(product.dueDate || "").trim()) return validationFailure(`${label}请选择交期`, { selector: `${row} [data-ai-field='internal-product-due-date']` });
    }
    return "";
  }
  if (orderSource.value === "crm_project" && !selectedCrmProject.value) return validationFailure("请先选择CRM商机", { stageId: "type", selector: "[data-ai-field='order.crm-opportunity']" });
  if (form.contractType === "standard" && crmCompanyEntitiesLoading.value) return validationFailure("正在读取 CRM 我司主体，请稍后再试", { stageId: "type", selector: "[data-ai-field='contract-signing-unit']" });
  if (form.contractType === "standard" && crmSigningUnitError.value) return validationFailure(crmSigningUnitError.value, { stageId: "type", selector: "[data-ai-field='contract-signing-unit']" });
  if (form.contractType === "standard" && !selectedCrmCompanyEntityId.value) return validationFailure("请选择 CRM 我司主体", { stageId: "type", selector: "[data-ai-field='contract-signing-unit']" });
  if (form.contractType === "standard" && !String(form.signingUnit || "").trim()) return validationFailure("请选择签约单位", { stageId: "type", selector: "[data-ai-field='contract-signing-unit']" });
  if (!selectedCrmCustomer.value || !crmCustomerId(selectedCrmCustomer.value)) return validationFailure("请选择CRM客户", { stageId: "basic", selector: orderSource.value === "manual" ? "[data-ai-field='crm-customer-search']" : "[data-ai-field='crm-customer-bound-name']" });
  if (!String(form.proposedSignDate || "").trim()) return validationFailure("请选择签订日期", { stageId: "basic", selector: "[data-ai-field='contract-signing-date']" });
  if (!String(form.projectName || "").trim()) return validationFailure("请输入项目名称", { stageId: "basic", selector: "[data-ai-field='contract-project-name']" });
  if (!form.products.length) return validationFailure("请至少添加一个产品", { stageId: "products", selector: orderSource.value === "manual" ? "[data-ai-action='manual-product-catalog.open']" : "" });
  for (const [index, product] of form.products.entries()) {
    const label = `第 ${index + 1} 个产品`;
    const row = `[data-ai-row='external-product-${index + 1}']`;
    if (!String(product.name || "").trim()) return validationFailure(`${label}请输入产品名称`, { stageId: "products", selector: `${row} [data-ai-field='external-product-name-${index + 1}']` });
    if (orderSource.value === "crm_project" && product.isEliminated) return validationFailure(`${label}是淘汰产品，请先移除`, { stageId: "products", selector: `${row} [data-ai-field='external-product-name-${index + 1}']` });
    if (orderSource.value !== "crm_project" && !product.makeBuy) return validationFailure(`${label}请选择自制外购`, { stageId: "products", selector: `${row} [aria-label='第 ${index + 1} 行自制外购']` });
    if (orderSource.value !== "crm_project" && !product.customized) return validationFailure(`${label}请选择是否定制`, { stageId: "products", selector: `${row} [aria-label='第 ${index + 1} 行是否定制']` });
    if (!(Number(product.quantity) > 0)) return validationFailure(`${label}请输入大于 0 的数量`, { stageId: "products", selector: `${row} [data-ai-field='external-product-quantity-${index + 1}']` });
    if (!String(product.unit || "").trim()) return validationFailure(`${label}请输入单位`, { stageId: "products", selector: `${row} [data-ai-field='external-product-unit-${index + 1}']` });
    if (orderSource.value === "crm_project" && !crmSolutionProductSnapshot(product).itemId) return validationFailure(`${label}不是当前CRM方案产品`, { stageId: "products", selector: `${row} [data-ai-field='external-product-code-${index + 1}']` });
  }
  return "";
}
async function sendPayload(payload) {
  busy.value = true;
  error.value = "";
  try {
    const response = await productionOrderApi.createOrder(payload);
    emit("created", response.item);
  } catch (reason) {
    if (reason?.code === "CRM_PRODUCT_OVER_ORDER_CONFIRM_REQUIRED") {
      crmOverOrderItems.value = overOrderItemsForPayload(payload);
      crmPendingPayload.value = payload;
      crmOverOrderConfirmOpen.value = true;
    } else {
      error.value = reason instanceof Error ? reason.message : "订单创建失败";
      validationFocusRequest.value = null;
      focusValidationTarget();
    }
  } finally {
    busy.value = false;
  }
}
async function submit() {
  if (createOperationPending.value) return;
  error.value = "";
  const validationError = validateRequiredFields();
  if (validationError) {
    error.value = validationError;
    focusValidationTarget();
    return;
  }
  submitPending.value = true;
  try {
    if (customerBusinessInfoEditing.value) {
      const businessInfoSaved = await saveCustomerBusinessInfo();
      if (!businessInfoSaved) return;
    }
    let payload;
    if (!isInternalOrder.value) {
      form.totalAmount = form.products.reduce((sum, item) => sum + Number(item.quantity || 0) * Number(item.unitPrice || 0), 0);
    }
    payload = buildSubmitPayload();
    const overItems = overOrderItemsForPayload(payload);
    if (overItems.length && payload.crmOverOrderConfirmed !== true) {
      crmOverOrderItems.value = overItems;
      crmPendingPayload.value = payload;
      crmOverOrderConfirmOpen.value = true;
      return;
    }
    await sendPayload(payload);
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : "订单创建失败";
    validationFocusRequest.value = null;
    focusValidationTarget();
  } finally {
    submitPending.value = false;
  }
}
async function confirmCrmOverOrder() {
  if (!crmPendingPayload.value || createOperationPending.value) return;
  const payload = { ...crmPendingPayload.value, crmOverOrderConfirmed: true };
  crmOverOrderConfirmOpen.value = false;
  crmPendingPayload.value = null;
  submitPending.value = true;
  try {
    await sendPayload(payload);
  } finally {
    submitPending.value = false;
  }
}
function cancelCrmOverOrder() {
  crmOverOrderConfirmOpen.value = false;
  crmPendingPayload.value = null;
}

watch(
  [
    orderSource,
    bindCrmOpportunity,
    selectedCrmProjectId,
    selectedCrmCustomer,
    selectedCrmContractId,
    selectedCrmCompanyEntityId,
    () => form,
    () => internalForm,
    () => customerBusinessInfoDraft,
  ],
  () => {
    if (draftTrackingReady.value) markDraftTouched();
  },
  { deep: true },
);

onMounted(async () => {
  window.addEventListener("beforeunload", handleBeforeUnload);
  document.addEventListener("pointerdown", handleDocumentPointerDown, true);
  window.addEventListener("resize", updateFloatingOverlayPositions);
  window.addEventListener("scroll", updateFloatingOverlayPositions, true);
  window.addEventListener("pointermove", handleCrmProductTablePointerMove);
  window.addEventListener("pointerup", handleCrmProductTablePointerUp);
  window.addEventListener("pointercancel", handleCrmProductTablePointerUp);
  // Settings drive option lists and standard clauses. Load them once for both
  // manual and CRM flows so the first render never contains hard-coded demo
  // values or stale choices.
  try {
    await loadBusinessSettings();
  } catch (reason) {
    // The local fallbacks keep the form usable when the settings endpoint is
    // temporarily unavailable; surface the failure only for internal options.
    if (isInternalOrder.value) internalResourcesError.value = reason instanceof Error ? reason.message : "业务设置读取失败";
  }
  if (!isInternalOrder.value) initializeExternalContractDefaults();
  if (!isInternalOrder.value) await loadCrmCompanyEntities();
  if (isInternalOrder.value) loadInternalResources();
  await nextTick();
  draftTrackingReady.value = true;
});

watch(filteredCrmProjects, (rows) => {
  if (crmHighlightedIndex.value >= rows.length) crmHighlightedIndex.value = Math.max(0, rows.length - 1);
});

watch(crmProjectPickerOpen, () => {
  nextTick(updateFloatingOverlayPositions);
});

watch(selectedCrmContractId, () => {
  if (orderSource.value === "crm_project") handleCrmContractChange();
});

watch(businessSettingValues, () => {
  if (!isInternalOrder.value) initializeExternalContractDefaults();
}, { deep: true });

watch(() => form.signingUnit, (unit, previous) => {
  if (isInternalOrder.value || form.contractType !== "standard") return;
  const current = String(form.deliveryInfo?.leadTimeText || "").trim();
  const previousDefault = signingUnitProfile(previous).deliveryLeadTime;
  if (!current || current === previousDefault) {
    form.deliveryInfo.leadTimeText = signingUnitProfile(unit).deliveryLeadTime || current;
  }
});

watch(() => form.products, () => {
  if (!isInternalOrder.value) recalculateAutoContractFees();
}, { deep: true });

watch(() => form.fees, updateShippingFeeMirror, { deep: true });

watch(() => form.deliveryDate, (value) => {
  if (String(form.deliveryInfo?.date || "") !== String(value || "")) form.deliveryInfo.date = value || "";
});

onBeforeUnmount(() => {
  window.clearTimeout(productCodeSearchTimer);
  window.clearTimeout(crmProjectSearchTimer);
  productCodeRequestSequence.value += 1;
  crmProjectRequestSequence.value += 1;
  crmCustomerDetailRequestSequence.value += 1;
  internalResourceRequestSequence.value += 1;
  crmCompanyEntityRequestSequence.value += 1;
  window.removeEventListener("beforeunload", handleBeforeUnload);
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
  window.removeEventListener("resize", updateFloatingOverlayPositions);
  window.removeEventListener("scroll", updateFloatingOverlayPositions, true);
  window.removeEventListener("pointermove", handleCrmProductTablePointerMove);
  window.removeEventListener("pointerup", handleCrmProductTablePointerUp);
  window.removeEventListener("pointercancel", handleCrmProductTablePointerUp);
  stopCrmProductTableDrag();
});
</script>

<template>
  <Teleport to="body">
    <div ref="createOrderDialogRef" class="create-order-drawer-layer" tabindex="-1" role="dialog" aria-modal="true" aria-labelledby="create-order-drawer-title" :aria-busy="createOperationPending || undefined" @keydown.capture="handleCreateOrderKeydown">
      <button class="create-order-drawer-backdrop" type="button" tabindex="-1" :disabled="createOperationPending" :aria-label="createOperationPending ? '订单创建中，请稍候' : '关闭创建生产订单'" v-backdrop-dismiss="requestCreateClose" />
      <aside class="create-order-drawer" @click.stop @input.capture="markDraftTouched" @change.capture="markDraftTouched">
        <header class="create-order-drawer-header">
          <div class="create-order-drawer-heading">
            <span class="create-order-drawer-icon"><ClipboardList /></span>
            <div>
              <div class="create-order-drawer-kicker">生产订单</div>
              <h2 id="create-order-drawer-title">创建生产订单</h2>
            </div>
          </div>
          <button class="icon-button" type="button" :title="createOperationPending ? '订单创建中，请稍候' : '关闭'" :aria-label="createOperationPending ? '订单创建中，请稍候' : '关闭'" :disabled="createOperationPending" @click="requestCreateClose"><X /></button>
        </header>
        <div class="create-order-drawer-body">
          <form id="create-order-form" class="form-stack" novalidate @submit.prevent="submit">
            <p v-if="error" ref="errorAlertRef" class="inline-alert is-error" role="alert" aria-live="assertive" tabindex="-1">{{ error }}</p>
            <section v-if="crmOverOrderConfirmOpen" class="create-order-confirm-panel">
              <div class="create-order-confirm-heading"><strong>确认超量下单</strong></div>
              <ul class="confirm-list"><li v-for="item in crmOverOrderItems" :key="item.itemId"><strong>{{ item.name }}</strong>：已下单 {{ item.existing }}，本次 {{ item.current }}，参考量 {{ item.reference }}</li></ul>
            </section>
            <section id="create-order-source-panel" class="form-section order-source-section">
              <div class="section-title-row"><div><h3>订单来源</h3></div></div>
              <div class="order-source-row">
                <div class="segmented-control" role="tablist" aria-orientation="horizontal" aria-label="订单类型">
                  <button id="create-order-source-tab-sales" type="button" role="tab" data-order-source-tab="sales" data-ai-action="order.create.type.sales" aria-controls="create-order-source-content" :aria-selected="orderCategory === 'sales'" :tabindex="orderCategory === 'sales' ? 0 : -1" :class="{ active: orderCategory === 'sales' }" :disabled="customerBusinessInfoContextLocked" @click="setOrderCategory('sales')" @keydown="handleOrderSourceKeydown">销售订单</button>
                  <button id="create-order-source-tab-internal" type="button" role="tab" data-order-source-tab="internal" data-ai-action="order.create.type.internal" aria-controls="create-order-source-content" :aria-selected="orderCategory === 'internal'" :tabindex="orderCategory === 'internal' ? 0 : -1" :class="{ active: orderCategory === 'internal' }" :disabled="customerBusinessInfoContextLocked" @click="setOrderCategory('internal')" @keydown="handleOrderSourceKeydown">内部需求</button>
                </div>
              </div>
            </section>
            <div id="create-order-source-content" class="create-order-source-content" role="tabpanel" :aria-labelledby="`create-order-source-tab-${orderCategory}`">
            <section v-if="isInternalOrder" class="form-section internal-order-meta-section" data-ai-component="internal-order-form">
              <div class="section-title-row">
                <div>
                  <h3>内部需求资料</h3>
                </div>
                <span class="internal-order-context"><span class="source-chip">客户：内部需求</span><span v-if="internalResourcesLoading" class="source-chip">正在读取选项</span></span>
              </div>
              <p v-if="internalResourcesError" class="inline-alert is-error" role="alert">{{ internalResourcesError }} <button class="text-button" type="button" @click="loadInternalResources({ force: true })">重试</button></p>
              <div class="form-grid columns-3 internal-order-meta-grid">
                <label class="required-field"><span>内部需求名称<b aria-hidden="true"> *</b></span><input v-model.trim="internalForm.projectName" data-ai-field="internal-order-title" placeholder="例如：展厅备样补充" autocomplete="off" /></label>
                <label class="required-field">
                  <span>内部订单属性<b aria-hidden="true"> *</b></span>
                  <OrderFormSelect
                    v-model="internalForm.internalAttribute"
                    :options="internalAttributeOptions"
                    :disabled="internalResourcesLoading || !internalAttributeOptions.length"
                    :loading="internalResourcesLoading"
                    required
                    data-ai-field="internal-order-attribute"
                    aria-label="内部订单属性"
                    placeholder="选择内部订单属性"
                    search-placeholder="搜索内部订单属性"
                    empty-text="暂无内部订单属性"
                  />
                  <small v-if="!internalResourcesLoading && !internalAttributeOptions.length">请先在业务设置中配置内部订单属性</small>
                </label>
                <label class="required-field">
                  <span>申请人<b aria-hidden="true"> *</b></span>
                  <OrderFormSelect
                    v-if="internalEmployees.length"
                    v-model="internalForm.applicantId"
                    :options="internalEmployeeOptions"
                    :disabled="internalResourcesLoading"
                    :loading="internalResourcesLoading"
                    :menu-min-width="260"
                    required
                    data-ai-field="internal-order-applicant"
                    aria-label="申请人"
                    placeholder="选择在职人员"
                    search-placeholder="搜索姓名或部门"
                    empty-text="暂无在职人员"
                    @change="selectInternalApplicant"
                  />
                  <input v-else v-model.trim="internalForm.applicant" data-ai-field="internal-order-applicant-name" :disabled="internalResourcesLoading" placeholder="输入申请人姓名" autocomplete="off" />
                  <small v-if="internalEmployees.length && selectedInternalApplicant">{{ selectedInternalApplicant.departments?.join(' / ') || '未分配部门' }}</small>
                </label>
                <label class="span-3 internal-note-field"><span>内部说明</span><textarea v-model.trim="internalForm.note" data-ai-field="internal-order-note" rows="3" placeholder="填写用途、使用场景或生产补充要求" /></label>
              </div>
            </section>
            <section v-else class="contract-workflow" data-ai-component="external-contract-workflow" aria-label="合同订单填写流程">
              <section id="create-order-contract-stage-type" class="contract-stage-card" :class="{ complete: stageComplete('type'), 'has-validation-error': stageHasValidationError('type') }" data-ai-stage="type">
                <button class="contract-stage-header" type="button" aria-controls="create-order-contract-stage-type-body" :aria-expanded="externalStageOpen.type" @click="toggleExternalStage('type')">
                  <span class="contract-stage-number" aria-hidden="true">{{ contractStageDefinitions[0].number }}</span><span class="contract-stage-header-copy"><strong>{{ contractStageDefinitions[0].title }}</strong></span>
                  <span class="contract-stage-state" :class="stageComplete('type') ? 'is-complete' : 'is-pending'">{{ contractStageStatusLabel('type') }}</span><ChevronDown :class="{ rotated: externalStageOpen.type }" aria-hidden="true" />
	                </button>
	                <div id="create-order-contract-stage-type-body" v-show="externalStageOpen.type" class="contract-stage-body">
	                  <p v-if="stageValidationMessage('type')" class="contract-stage-validation" data-ai-status="order-create-stage-error">{{ stageValidationMessage('type') }}</p>
                  <div class="stage-opportunity-row">
                    <div class="opportunity-binding-field">
                      <label class="opportunity-binding-label" for="create-order-bind-opportunity">
                        <span id="create-order-bind-opportunity-label">是否绑定商机</span>
                        <span class="opportunity-binding-control">
                          <input id="create-order-bind-opportunity" type="checkbox" :checked="bindCrmOpportunity" :disabled="customerBusinessInfoContextLocked" aria-labelledby="create-order-bind-opportunity-label" data-ai-field="order.bind-opportunity" data-ai-action="order.create.bind-opportunity" @change="setOpportunityBinding($event.target.checked)" />
                          <span class="opportunity-binding-track" aria-hidden="true"><span /></span>
                          <span class="opportunity-binding-state" aria-hidden="true">{{ bindCrmOpportunity ? '绑定' : '不绑定' }}</span>
                        </span>
                      </label>
                    </div>
                    <div v-if="bindCrmOpportunity" class="crm-opportunity-picker-field">
                      <label for="create-order-crm-opportunity">选择商机</label>
                      <div class="crm-project-inline-picker">
                        <div ref="crmProjectPickerRoot" class="crm-project-combobox" :class="{ open: crmProjectPickerOpen, selected: selectedCrmProjectId }">
                          <Search class="crm-project-search-icon" aria-hidden="true" />
	                          <input id="create-order-crm-opportunity" ref="crmProjectInputRef" type="search" :value="crmProjectQuery" :disabled="customerBusinessInfoContextLocked" :placeholder="crmProjectLoading && !crmProjects.length ? '正在读取CRM商机...' : '输入商机名称、客户或负责人'" role="combobox" aria-label="筛选并选择CRM商机" aria-autocomplete="list" :aria-expanded="crmProjectPickerOpen" aria-controls="crm-project-options" :aria-activedescendant="crmProjectPickerOpen && filteredCrmProjects.length ? `crm-project-option-${crmHighlightedIndex}` : undefined" autocomplete="off" data-ai-field="order.crm-opportunity" @focus="openCrmProjectPicker" @click="openCrmProjectPicker" @input="handleCrmProjectQuery" @keydown="handleCrmProjectKeydown" />
                          <button v-if="selectedCrmProjectId" class="crm-project-clear" type="button" title="清除已选商机" aria-label="清除已选商机" :disabled="customerBusinessInfoContextLocked" @click="clearCrmProject"><X /></button>
                          <button class="crm-project-toggle" type="button" :title="crmProjectPickerOpen ? '收起商机列表' : '展开商机列表'" :aria-label="crmProjectPickerOpen ? '收起商机列表' : '展开商机列表'" :disabled="customerBusinessInfoContextLocked" tabindex="-1" @click="crmProjectPickerOpen ? closeCrmProjectPicker() : openCrmProjectPicker()"><ChevronDown /></button>
                        </div>
                        <button class="icon-button" type="button" title="刷新CRM商机" aria-label="刷新CRM商机" data-ai-action="order.create.crm-opportunity.refresh" :disabled="crmProjectLoading || customerBusinessInfoContextLocked" @click="loadCrmProjects({ reset: true })"><RefreshCcw :class="{ spinning: crmProjectLoading }" /></button>
                      </div>
                    </div>
                    <p v-if="orderSource === 'crm_project' && crmError" class="inline-alert is-error stage-opportunity-error" role="alert" aria-live="assertive">{{ crmError }}</p>
                  </div>
                  <div class="form-grid columns-2 contract-type-grid">
                    <label class="required-field"><span>合同类型</span><OrderFormSelect v-model="form.contractType" :options="contractTypeOptions" :clearable="false" :searchable="false" required data-ai-field="contract-type" aria-label="合同类型" @change="handleContractTypeChange" /></label>
                    <label :class="{ 'required-field': form.contractType === 'standard' }">
                      <span>签约单位</span>
                      <OrderFormSelect
                        v-model="signingUnitSelectValue"
                        :options="signingUnitOptions"
                        :disabled="form.contractType === 'nonstandard' || crmCompanyEntitiesLoading"
                        :loading="crmCompanyEntitiesLoading"
                        :invalid="Boolean(crmSigningUnitError)"
                        :clearable="false"
                        :required="form.contractType === 'standard'"
                        data-ai-field="contract-signing-unit"
                        aria-label="签约单位"
                        aria-describedby="crm-signing-unit-feedback"
                        :placeholder="form.contractType === 'nonstandard' ? '非标合同无需选择' : '请选择 CRM 我司主体'"
                        search-placeholder="搜索签约单位"
                        empty-text="暂无可选我司主体"
                      />
                      <small v-if="crmSigningUnitError" id="crm-signing-unit-feedback" class="signing-unit-feedback" role="alert">
                        <span>{{ crmSigningUnitError }}</span>
                        <button v-if="crmCompanyEntitiesLoadError" class="text-button" type="button" :disabled="crmCompanyEntitiesLoading" @click="loadCrmCompanyEntities({ force: true })">重试</button>
                      </small>
                    </label>
                  </div>
                  <div v-if="orderSource === 'crm_project' && selectedCrmProject" class="crm-project-summary contract-context-summary">
                    <span class="source-chip">CRM商机：{{ selectedCrmProject.name || selectedCrmProject.id }}</span><span class="source-chip">产品 {{ form.products.length }} 项</span><span v-if="crmOpportunityControl?.lockStatus === 'locked'" class="source-chip is-warning">已锁单</span>
	                    <button v-if="crmOpportunityLockEnabled" class="text-button" type="button" data-ai-action="order.create.crm-opportunity.lock-toggle" @click="requestCrmProjectLockChange(crmOpportunityControl?.lockStatus === 'locked' ? 'unlock' : 'lock')">{{ crmOpportunityControl?.lockStatus === 'locked' ? '解除锁定' : '锁定商机' }}</button>
                  </div>
                </div>
              </section>

              <section id="create-order-contract-stage-basic" class="contract-stage-card" :class="{ complete: stageComplete('basic'), 'has-validation-error': stageHasValidationError('basic') }" data-ai-stage="basic">
                <button class="contract-stage-header" type="button" aria-controls="create-order-contract-stage-basic-body" :aria-expanded="externalStageOpen.basic" @click="toggleExternalStage('basic')">
                  <span class="contract-stage-number" aria-hidden="true">{{ contractStageDefinitions[1].number }}</span><span class="contract-stage-header-copy"><strong>{{ contractStageDefinitions[1].title }}</strong></span>
                  <span class="contract-stage-state" :class="stageComplete('basic') ? 'is-complete' : 'is-pending'">{{ contractStageStatusLabel('basic') }}</span><ChevronDown :class="{ rotated: externalStageOpen.basic }" aria-hidden="true" />
	                </button>
	                <div id="create-order-contract-stage-basic-body" v-show="externalStageOpen.basic" class="contract-stage-body">
	                  <p v-if="stageValidationMessage('basic')" class="contract-stage-validation" data-ai-status="order-create-stage-error">{{ stageValidationMessage('basic') }}</p>
                  <div class="form-grid columns-3 order-meta-grid">
                    <label class="required-field"><span>签订日期</span><input v-model="form.proposedSignDate" type="date" required data-ai-field="contract-signing-date" aria-label="签订日期" /></label>
                    <CrmCustomerPicker v-if="orderSource === 'manual'" v-model="selectedCrmCustomer" label="客户名称" required :disabled="customerBusinessInfoContextLocked" @select="handleCrmCustomerSelect" />
                    <label v-else class="crm-customer-readonly-field required-field"><span>客户名称</span><input :value="form.customerName" readonly required data-ai-field="crm-customer-bound-name" aria-label="客户名称" placeholder="请选择 CRM 商机" /></label>
                    <label class="required-field"><span>项目名称</span><input v-model.trim="form.projectName" :readonly="orderSource === 'crm_project'" required data-ai-field="contract-project-name" aria-label="项目名称" placeholder="输入项目名称" /></label>
                  </div>
                  <section class="customer-business-section" data-ai-component="crm-customer-business-info" :aria-busy="crmCustomerDetailLoading || customerBusinessInfoSaving">
                    <div class="customer-business-header">
                      <h3>客户工商信息</h3>
                      <div class="customer-business-actions">
                        <span v-if="crmCustomerDetailLoading" class="customer-business-status" role="status"><Loader2 class="spinning" />读取中</span>
                        <button v-else-if="selectedCrmCustomer && selectedCrmCustomer.canEdit === true && !customerBusinessInfoEditing" class="customer-business-edit" type="button" aria-label="编辑客户工商信息" data-ai-action="crm-customer.business-info.edit" @click="beginCustomerBusinessInfoEdit"><Pencil />编辑</button>
                        <template v-else-if="selectedCrmCustomer && customerBusinessInfoEditing">
                          <button class="customer-business-cancel" type="button" aria-label="取消编辑客户工商信息" data-ai-action="crm-customer.business-info.cancel" :disabled="customerBusinessInfoSaving" @click="cancelCustomerBusinessInfoEdit">取消</button>
                          <button class="customer-business-save" type="button" aria-label="保存客户工商信息" data-ai-action="crm-customer.business-info.save" :disabled="customerBusinessInfoSaving" @click="saveCustomerBusinessInfo"><Loader2 v-if="customerBusinessInfoSaving" class="spinning" /><Check v-else />{{ customerBusinessInfoSaving ? '保存中' : '保存' }}</button>
                        </template>
                        <span v-else-if="selectedCrmCustomer" class="customer-business-status">只读</span>
                      </div>
                    </div>
                    <div class="customer-business-grid">
                      <label v-for="field in customerBusinessFields" :key="field.key">
                        <span>{{ field.label }}</span>
                        <textarea
                          v-if="field.multiline"
                          :value="customerBusinessInfoValue(field.key)"
                          :readonly="!customerBusinessInfoEditing"
                          :disabled="!selectedCrmCustomer || crmCustomerDetailLoading || customerBusinessInfoSaving"
                          :aria-label="field.label"
                          :data-ai-field="field.ai"
                          :placeholder="selectedCrmCustomer ? '' : '-'"
                          rows="1"
                          @input="updateCustomerBusinessInfoDraft(field.key, $event.target.value)"
                        />
                        <input
                          v-else
                          :value="customerBusinessInfoValue(field.key)"
                          :readonly="!customerBusinessInfoEditing"
                          :disabled="!selectedCrmCustomer || crmCustomerDetailLoading || customerBusinessInfoSaving"
                          :aria-label="field.label"
                          :data-ai-field="field.ai"
                          :placeholder="selectedCrmCustomer ? '' : '-'"
                          :inputmode="field.key === 'businessPhone' ? 'tel' : undefined"
                          autocomplete="off"
                          @input="updateCustomerBusinessInfoDraft(field.key, $event.target.value)"
                        />
                      </label>
                    </div>
                    <p v-if="customerBusinessInfoError" class="customer-business-error" role="alert" aria-live="assertive">{{ customerBusinessInfoError }}</p>
                  </section>
                </div>
              </section>

              <section id="create-order-contract-stage-products" class="contract-stage-card" :class="{ complete: stageComplete('products'), 'has-validation-error': stageHasValidationError('products') }" data-ai-stage="products">
                <button class="contract-stage-header" type="button" aria-controls="create-order-contract-stage-products-body" :aria-expanded="externalStageOpen.products" @click="toggleExternalStage('products')">
                  <span class="contract-stage-number" aria-hidden="true">{{ contractStageDefinitions[2].number }}</span><span class="contract-stage-header-copy"><strong>{{ contractStageDefinitions[2].title }}</strong></span>
                  <span class="contract-stage-state" :class="stageComplete('products') ? 'is-complete' : 'is-pending'">{{ contractStageStatusLabel('products') }}</span><ChevronDown :class="{ rotated: externalStageOpen.products }" aria-hidden="true" />
	                </button>
	                <div id="create-order-contract-stage-products-body" v-show="externalStageOpen.products" class="contract-stage-body">
	                  <p v-if="stageValidationMessage('products')" class="contract-stage-validation" data-ai-status="order-create-stage-error">{{ stageValidationMessage('products') }}</p>
                  <div class="section-title-row"><div class="crm-product-section-title"><div><h3>{{ orderSource === 'crm_project' ? '已选产品' : '产品明细' }}</h3></div><span class="crm-product-count">{{ form.products.length }} 项</span></div><button v-if="orderSource === 'manual'" class="secondary-button" type="button" data-ai-action="manual-product-catalog.open" @click="addManualProduct"><Plus /> 新增产品</button></div>
                  <div class="order-product-subform-viewport external-product-subform-viewport" :class="{ 'is-crm-product-subform': orderSource === 'crm_project' }" @pointerdown="startCrmProductTableDrag">
                    <div class="order-product-subform external-product-subform" role="table" aria-label="产品明细子表单">
                      <div class="order-product-subform-head" role="row"><span role="columnheader">金蝶代码</span><span role="columnheader">自制外购</span><span role="columnheader">产品名称</span><span role="columnheader">规格型号</span><span role="columnheader">单位</span><span role="columnheader">数量</span><span role="columnheader">纳期</span><span role="columnheader">定制</span><span role="columnheader">发货方式</span><span role="columnheader">标签内容</span><span role="columnheader">品牌型号</span><span role="columnheader">定制内容</span><span role="columnheader">销售单价</span><span role="columnheader">成本价</span><span role="columnheader">税率</span><span role="columnheader">合同产品类型</span><span role="columnheader">产品需求说明</span><span role="columnheader">定制附件</span><span role="columnheader">备注</span><span role="columnheader">操作</span></div>
                      <div v-for="(product, index) in form.products" :key="index" class="order-product-subform-row" role="row" :data-ai-row="`external-product-${index + 1}`">
                        <div class="order-product-cell product-code-cell" role="cell"><span class="order-product-cell-label">金蝶代码</span><input :value="product.productCode" readonly :aria-label="`第 ${index + 1} 行金蝶代码`" :data-ai-field="`external-product-code-${index + 1}`" title="金蝶代码由产品库带入，不可编辑" /></div>
                        <div class="order-product-cell product-dropdown-cell" role="cell"><span class="order-product-cell-label">自制外购</span><TableFilterMenu v-model="product.makeBuy" :options="productDropdownOptions.makeBuy" searchable commit-on-select portal :portal-min-width="150" placeholder="" search-placeholder="" menu-width-class="w-[150px]" :aria-label="`第 ${index + 1} 行自制外购`" /></div>
                        <label class="order-product-cell order-product-name-cell" role="cell"><span class="order-product-cell-label">产品名称</span><input v-model.trim="product.name" :aria-label="`第 ${index + 1} 行产品名称`" :data-ai-field="`external-product-name-${index + 1}`" required /></label>
                        <label class="order-product-cell" role="cell"><span class="order-product-cell-label">规格型号</span><input v-model.trim="product.specification" :aria-label="`第 ${index + 1} 行规格型号`" :data-ai-field="`external-product-specification-${index + 1}`" /></label>
                        <label class="order-product-cell" role="cell"><span class="order-product-cell-label">单位</span><input v-model.trim="product.unit" :aria-label="`第 ${index + 1} 行单位`" :data-ai-field="`external-product-unit-${index + 1}`" required /></label>
                        <label class="order-product-cell" role="cell"><span class="order-product-cell-label">数量</span><input v-model.number="product.quantity" :aria-label="`第 ${index + 1} 行数量`" :data-ai-field="`external-product-quantity-${index + 1}`" min="0.001" step="0.001" type="number" required /></label>
                        <label class="order-product-cell" role="cell"><span class="order-product-cell-label">纳期</span><input v-model="product.dueDate" :aria-label="`第 ${index + 1} 行纳期`" :data-ai-field="`external-product-due-date-${index + 1}`" type="date" @change="syncDeliveryDateFromProducts" /></label>
                        <div class="order-product-cell product-dropdown-cell" role="cell"><span class="order-product-cell-label">定制</span><TableFilterMenu v-model="product.customized" :options="productDropdownOptions.customized" searchable commit-on-select portal :portal-min-width="150" placeholder="" search-placeholder="" menu-width-class="w-[150px]" :aria-label="`第 ${index + 1} 行是否定制`" /></div>
                        <label class="order-product-cell" role="cell"><span class="order-product-cell-label">发货方式</span><input v-model.trim="product.shippingMethod" :aria-label="`第 ${index + 1} 行发货方式`" :data-ai-field="`external-product-shipping-method-${index + 1}`" /></label>
                        <label class="order-product-cell" role="cell"><span class="order-product-cell-label">标签内容</span><input v-model.trim="product.labelContent" :aria-label="`第 ${index + 1} 行标签内容`" :data-ai-field="`external-product-label-content-${index + 1}`" /></label>
                        <label class="order-product-cell" role="cell"><span class="order-product-cell-label">品牌型号</span><input v-model.trim="product.brandModel" :aria-label="`第 ${index + 1} 行品牌型号`" :data-ai-field="`external-product-brand-model-${index + 1}`" /></label>
                        <label class="order-product-cell" role="cell"><span class="order-product-cell-label">定制内容</span><input v-model.trim="product.customContent" :aria-label="`第 ${index + 1} 行定制内容`" :data-ai-field="`external-product-custom-content-${index + 1}`" /></label>
                        <label class="order-product-cell" role="cell"><span class="order-product-cell-label">销售单价</span><input v-model.number="product.unitPrice" :aria-label="`第 ${index + 1} 行销售单价`" :data-ai-field="`external-product-unit-price-${index + 1}`" min="0" step="0.01" type="number" placeholder="0.00" /></label>
                        <label class="order-product-cell" role="cell"><span class="order-product-cell-label">成本价</span><input v-model.number="product.costPrice" :aria-label="`第 ${index + 1} 行成本价`" :data-ai-field="`external-product-cost-price-${index + 1}`" min="0" step="0.01" type="number" placeholder="0.00" /></label>
                        <div class="order-product-cell product-tax-cell" role="cell"><span class="order-product-cell-label">税率</span><div class="product-tax-input"><input v-model.number="product.taxRate" :aria-label="`第 ${index + 1} 行税率`" :data-ai-field="`external-product-tax-rate-${index + 1}`" min="0" max="100" step="0.01" type="number" /><span aria-hidden="true">%</span></div></div>
                        <div class="order-product-cell product-type-cell" role="cell"><span class="order-product-cell-label">合同产品类型</span><OrderFormSelect v-model="product.productType" :options="contractProductTypeOptions" :clearable="false" :searchable="false" :menu-min-width="150" :aria-label="`第 ${index + 1} 行合同产品类型`" :data-ai-field="`external-product-type-${index + 1}`" placeholder="选择产品类型" /></div>
                        <label class="order-product-cell" role="cell"><span class="order-product-cell-label">产品需求说明</span><input v-model.trim="product.requirement" :aria-label="`第 ${index + 1} 行产品需求说明`" :data-ai-field="`external-product-requirement-${index + 1}`" placeholder="填写需求说明" /></label>
                        <div class="order-product-cell product-attachment-cell" role="cell"><span class="order-product-cell-label">定制附件</span><label class="product-attachment-control" :title="product.customFilesText || '选择定制附件'"><input class="product-attachment-input" type="file" multiple :aria-label="`第 ${index + 1} 行定制附件`" :data-ai-field="`external-product-attachments-${index + 1}`" @change="handleProductAttachmentChange(index, $event)" /><span class="product-attachment-button"><Paperclip aria-hidden="true" />选择文件</span><span class="product-attachment-name">{{ attachmentNames(product.customFilesText).length ? `已选 ${attachmentNames(product.customFilesText).length} 个` : '未选择' }}</span></label></div>
                        <label class="order-product-cell" role="cell"><span class="order-product-cell-label">备注</span><input v-model.trim="product.remark" :aria-label="`第 ${index + 1} 行备注`" :data-ai-field="`external-product-remark-${index + 1}`" placeholder="填写备注" /></label>
                        <div class="order-product-cell order-product-action-cell" role="cell"><span class="order-product-cell-label">操作</span><button class="icon-button danger" type="button" title="删除产品" :disabled="orderSource === 'crm_project'" @click="removeProduct(index)"><Trash2 /></button></div>
                      </div>
                      <p v-if="!form.products.length" class="empty-copy order-product-empty">{{ orderSource === 'crm_project' ? (selectedCrmProjectId ? '当前商机暂无可下单产品。' : '请先选择商机，产品将从商机中带入。') : '暂无产品，请点击“新增产品”。' }}</p>
                    </div>
                  </div>
                  <div class="contract-total-summary" aria-live="polite"><span>产品金额 <strong>{{ formatMoney(externalTotals.amount) }}</strong></span><span>产品成本 <strong>{{ formatMoney(externalTotals.cost) }}</strong></span><span>我方承担费用 <strong>{{ formatMoney(externalFeeTotals.supplier) }}</strong></span><span>预计毛利 <strong :class="{ 'is-negative': contractGrossProfit < 0 }">{{ formatMoney(contractGrossProfit) }}</strong></span><span>毛利率 <strong>{{ contractGrossMargin.toFixed(2) }}%</strong></span></div>
                </div>
              </section>

              <section id="create-order-contract-stage-fees" class="contract-stage-card" :class="{ complete: stageComplete('fees') }" data-ai-stage="fees">
                <button class="contract-stage-header" type="button" aria-controls="create-order-contract-stage-fees-body" :aria-expanded="externalStageOpen.fees" @click="toggleExternalStage('fees')"><span class="contract-stage-number" aria-hidden="true">{{ contractStageDefinitions[3].number }}</span><span class="contract-stage-header-copy"><strong>{{ contractStageDefinitions[3].title }}</strong></span><span class="contract-stage-state" :class="stageComplete('fees') ? 'is-complete' : 'is-pending'">{{ contractStageStatusLabel('fees') }}</span><ChevronDown :class="{ rotated: externalStageOpen.fees }" aria-hidden="true" /></button>
                <div id="create-order-contract-stage-fees-body" v-show="externalStageOpen.fees" class="contract-stage-body">
                  <div class="contract-fee-table" role="table" aria-label="订单辅助费用">
                    <div class="contract-fee-row contract-fee-row-head" role="row"><span role="columnheader">费用项目</span><span role="columnheader">承担方</span><span role="columnheader">预算金额</span><span role="columnheader">计算说明和备注</span></div>
                    <div v-for="(fee, index) in form.fees" :key="fee._draftKey || fee.name" class="contract-fee-row" role="row">
                      <span class="contract-fee-name" role="cell" :aria-label="`第 ${index + 1} 行费用项目：${fee.name}`">{{ fee.name }}</span>
                      <label role="cell"><span class="sr-only">承担方</span><OrderFormSelect v-model="fee.owner" :options="contractFeeOwners" :clearable="false" :searchable="false" :menu-min-width="148" :aria-label="`第 ${index + 1} 行费用承担方`" /></label>
                      <div class="contract-fee-budget-cell" role="cell">
                        <label class="sr-only" :for="`contract-fee-amount-${index}`">第 {{ index + 1 }} 行费用预算金额</label>
                        <input :id="`contract-fee-amount-${index}`" v-model.number="fee.amount" min="0" step="0.01" type="number" placeholder="留空待定" @input="markFeeManual(fee)" />
                        <button class="icon-button" type="button" title="按距离、体积或产品服务单价计算" :aria-label="`计算${fee.name}预算`" @click="openContractFeeBudget(fee)"><Calculator /></button>
                      </div>
                      <label role="cell"><span class="sr-only">计算说明和备注</span><input :value="contractFeeDescription(fee)" :aria-label="`第 ${index + 1} 行费用计算说明和备注`" maxlength="500" placeholder="填写计算说明或备注" @input="updateContractFeeDescription(fee, $event.target.value)" /></label>
                    </div>
                  </div>
                  <div class="contract-fee-summary"><span>客户承担 {{ formatMoney(externalFeeTotals.customer) }}</span><span>我方承担 {{ formatMoney(externalFeeTotals.supplier) }}</span></div>
                </div>
              </section>

              <section id="create-order-contract-stage-payment" class="contract-stage-card" :class="{ complete: stageComplete('payment') }" data-ai-stage="payment">
                <button class="contract-stage-header" type="button" aria-controls="create-order-contract-stage-payment-body" :aria-expanded="externalStageOpen.payment" @click="toggleExternalStage('payment')"><span class="contract-stage-number" aria-hidden="true">{{ contractStageDefinitions[4].number }}</span><span class="contract-stage-header-copy"><strong>{{ contractStageDefinitions[4].title }}</strong></span><span class="contract-stage-state" :class="stageComplete('payment') ? 'is-complete' : 'is-pending'">{{ contractStageStatusLabel('payment') }}</span><ChevronDown :class="{ rotated: externalStageOpen.payment }" aria-hidden="true" /></button>
                <div id="create-order-contract-stage-payment-body" v-show="externalStageOpen.payment" class="contract-stage-body">
                  <div class="segmented-control contract-payment-mode" role="tablist" aria-orientation="horizontal" aria-label="付款方案类型"><button type="button" role="tab" data-payment-mode-tab="standard" :aria-selected="form.paymentPlan.mode === 'standard'" :tabindex="form.paymentPlan.mode === 'standard' ? 0 : -1" :class="{ active: form.paymentPlan.mode === 'standard' }" @click="setPaymentMode('standard')" @keydown="handlePaymentModeKeydown">标准比例</button><button type="button" role="tab" data-payment-mode-tab="manual" :aria-selected="form.paymentPlan.mode === 'manual'" :tabindex="form.paymentPlan.mode === 'manual' ? 0 : -1" :class="{ active: form.paymentPlan.mode === 'manual' }" @click="setPaymentMode('manual')" @keydown="handlePaymentModeKeydown">手工约定</button></div>
                  <div v-if="form.paymentPlan.mode === 'standard'" class="form-grid columns-3 payment-detail-grid"><label><span>预付款比例</span><div class="suffix-input"><input v-model.number="form.paymentPlan.advancePercent" min="0" max="100" step="1" type="number" @input="form.paymentPercent = form.paymentPlan.advancePercent" /><span>%</span></div></label><div class="payment-amount-read"><span>预付款金额</span><strong>{{ formatMoney(externalTotals.amount * Number(form.paymentPlan.advancePercent || 0) / 100) }}</strong></div><div class="payment-amount-read"><span>发货前余额</span><strong>{{ formatMoney(externalTotals.amount * (100 - Number(form.paymentPlan.advancePercent || 0)) / 100) }}</strong></div></div>
                  <div v-else class="form-grid"><label><span>手工付款约定</span><textarea v-model.trim="form.paymentPlan.manualTerm" rows="3" placeholder="填写付款节点、比例、验收条件和时间；该内容会进入合同草稿。" @input="form.paymentTerms = form.paymentPlan.manualTerm" /></label></div>
                </div>
              </section>

              <section id="create-order-contract-stage-delivery" class="contract-stage-card" :class="{ complete: stageComplete('delivery') }" data-ai-stage="delivery">
                <button class="contract-stage-header" type="button" aria-controls="create-order-contract-stage-delivery-body" :aria-expanded="externalStageOpen.delivery" @click="toggleExternalStage('delivery')"><span class="contract-stage-number" aria-hidden="true">{{ contractStageDefinitions[5].number }}</span><span class="contract-stage-header-copy"><strong>{{ contractStageDefinitions[5].title }}</strong></span><span class="contract-stage-state" :class="stageComplete('delivery') ? 'is-complete' : 'is-pending'">{{ contractStageStatusLabel('delivery') }}</span><ChevronDown :class="{ rotated: externalStageOpen.delivery }" aria-hidden="true" /></button>
                <div id="create-order-contract-stage-delivery-body" v-show="externalStageOpen.delivery" class="contract-stage-body">
                  <div class="form-grid columns-2 contract-delivery-grid">
                    <label><span>交货日期</span><input :value="form.deliveryDate" type="date" @input="handleDeliveryDateInput($event.target.value)" /></label>
                    <label><span>标准货期</span><input :value="`${contractStandardLeadDays} 天`" class="contract-delivery-readonly" readonly aria-label="标准货期" /></label>
                    <label><span>交货时间说明</span><input v-model.trim="form.deliveryInfo.leadTimeText" placeholder="例如：预付款到账后25天左右" /></label>
                    <label><span>收货地址和收货人信息</span><textarea v-model.trim="form.deliveryInfo.address" rows="2" placeholder="填写收货地址、收货人和联系电话" /></label>
                    <label><span>包装要求</span><textarea v-model.trim="form.deliveryInfo.packageRequirement" rows="3" placeholder="填写包装要求" /></label>
                    <label><span>运输要求</span><textarea v-model.trim="form.deliveryInfo.transportRequirement" rows="3" placeholder="填写运输要求" /></label>
                  </div>
                </div>
              </section>

              <section id="create-order-contract-stage-clauses" class="contract-stage-card" :class="{ complete: stageComplete('clauses') }" data-ai-stage="clauses">
                <button class="contract-stage-header" type="button" aria-controls="create-order-contract-stage-clauses-body" :aria-expanded="externalStageOpen.clauses" @click="toggleExternalStage('clauses')"><span class="contract-stage-number" aria-hidden="true">{{ contractStageDefinitions[6].number }}</span><span class="contract-stage-header-copy"><strong>{{ contractStageDefinitions[6].title }}</strong></span><span class="contract-stage-state" :class="stageComplete('clauses') ? 'is-complete' : 'is-pending'">{{ contractStageStatusLabel('clauses') }}</span><ChevronDown :class="{ rotated: externalStageOpen.clauses }" aria-hidden="true" /></button>
                <div id="create-order-contract-stage-clauses-body" v-show="externalStageOpen.clauses" class="contract-stage-body"><div class="contract-clause-grid"><label v-for="field in clauseFields" :key="field.key" :class="{ 'span-2': field.key === 'custodySignoff' || field.key === 'ownershipTransfer' || field.key === 'breach' || field.key === 'other' }"><span>{{ field.label }}</span><textarea v-model.trim="form.clauses[field.key]" rows="3" :placeholder="form.contractType === 'standard' ? '已载入标准条款，可按实际情况调整' : '填写本合同约定内容'" /></label></div><div class="contract-archive-grid"><AttachmentUploadField id="contract-attachments" v-model="form.contractAttachmentsText" label="合同附件" name="contractAttachments" /><AttachmentUploadField id="order-attachments" v-model="form.orderAttachmentsText" label="订单附件" name="orderAttachments" /><label class="span-2"><span>内部补充说明</span><textarea v-model.trim="form.internalData.reviewNote" rows="3" placeholder="填写价格、交付、条款或风险审核说明" /></label><label><span>其他说明</span><textarea v-model.trim="form.internalData.supplierPayment" rows="3" placeholder="填写其他补充内容（可选）" /></label></div><div class="contract-stage-actions"><button class="secondary-button" type="button" @click="openContractPreview"><FileText />预览合同</button><button class="secondary-button" type="button" @click="exportContract"><Download />导出草稿</button></div></div>
              </section>
            </section>
      <section v-if="isInternalOrder" class="form-section internal-product-section" data-ai-component="internal-order-products">
        <div class="section-title-row">
          <div class="crm-product-section-title">
            <div>
              <h3>产品库选品</h3>
            </div>
            <span class="crm-product-count">{{ internalForm.products.length }} 项</span>
          </div>
          <button class="secondary-button" type="button" data-ai-action="internal-product-catalog.open" @click="addInternalProduct"><Plus /> 新增产品</button>
        </div>
        <div class="internal-order-total-strip" aria-live="polite">
          <span>预计金额 <strong>¥ {{ internalTotals.amount.toFixed(2) }}</strong></span>
          <span>预计成本 <strong>¥ {{ internalTotals.cost.toFixed(2) }}</strong></span>
        </div>
        <div class="order-product-subform-viewport internal-product-subform-viewport" @pointerdown="startCrmProductTableDrag">
          <div class="order-product-subform internal-product-subform" role="table" aria-label="内部需求产品明细">
            <div class="order-product-subform-head" role="row">
              <span role="columnheader">金蝶代码</span>
              <span role="columnheader">产品名称</span>
              <span role="columnheader">规格型号</span>
              <span role="columnheader">单位</span>
              <span role="columnheader">出厂价</span>
              <span role="columnheader">数量</span>
              <span role="columnheader">成本</span>
              <span role="columnheader">交期</span>
              <span role="columnheader">操作</span>
            </div>
            <div v-for="(product, index) in internalForm.products" :key="index" class="order-product-subform-row" role="row" :data-ai-row="`internal-product-${index + 1}`">
              <div class="order-product-cell product-code-cell product-code-picker-anchor" role="cell">
                <span class="order-product-cell-label">金蝶代码</span>
                <input
                  :value="product.productCode"
                  readonly
                  :aria-label="`第 ${index + 1} 行金蝶代码`"
                  data-ai-field="internal-product-code"
                  title="金蝶代码由产品库带入，不可编辑"
                />
              </div>
              <label class="order-product-cell order-product-name-cell" role="cell"><span class="order-product-cell-label">产品名称</span><input v-model.trim="product.name" :aria-label="`第 ${index + 1} 行产品名称`" data-ai-field="internal-product-name" /></label>
              <label class="order-product-cell" role="cell"><span class="order-product-cell-label">规格型号</span><input v-model.trim="product.specification" :aria-label="`第 ${index + 1} 行规格型号`" data-ai-field="internal-product-specification" /></label>
              <label class="order-product-cell" role="cell"><span class="order-product-cell-label">单位</span><input v-model.trim="product.unit" :aria-label="`第 ${index + 1} 行单位`" data-ai-field="internal-product-unit" /></label>
              <label class="order-product-cell internal-money-cell" role="cell"><span class="order-product-cell-label">出厂价</span><input v-model.number="product.factoryPrice" :aria-label="`第 ${index + 1} 行出厂价`" data-ai-field="internal-product-factory-price" min="0" step="0.01" type="number" placeholder="0.00" /></label>
              <label class="order-product-cell" role="cell"><span class="order-product-cell-label">数量</span><input v-model.number="product.quantity" :aria-label="`第 ${index + 1} 行数量`" data-ai-field="internal-product-quantity" min="0.001" step="0.001" type="number" placeholder="0" /></label>
              <label class="order-product-cell internal-money-cell" role="cell"><span class="order-product-cell-label">成本</span><input v-model.number="product.costPrice" :aria-label="`第 ${index + 1} 行成本`" data-ai-field="internal-product-cost" min="0" step="0.01" type="number" placeholder="0.00" /></label>
              <label class="order-product-cell" role="cell"><span class="order-product-cell-label">交期</span><input v-model="product.dueDate" :aria-label="`第 ${index + 1} 行交期`" data-ai-field="internal-product-due-date" type="date" /></label>
              <div class="order-product-cell order-product-action-cell" role="cell"><span class="order-product-cell-label">操作</span><button class="icon-button danger" type="button" :aria-label="`删除第 ${index + 1} 行产品`" title="删除产品" @click="removeProduct(index)"><Trash2 /></button></div>
            </div>
            <p v-if="!internalForm.products.length" class="empty-copy order-product-empty">暂无已选产品</p>
          </div>
        </div>
      </section>
            </div>
          </form>
        </div>
        <footer class="create-order-drawer-footer">
          <template v-if="crmOverOrderConfirmOpen">
            <button class="secondary-button" type="button" :disabled="createOperationPending" @click="cancelCrmOverOrder">返回修改</button>
            <button class="primary-button" type="button" :disabled="createOperationPending" @click="confirmCrmOverOrder">确认超量下单</button>
          </template>
          <template v-else>
            <button class="secondary-button" type="button" :disabled="createOperationPending" @click="requestCreateClose">取消</button>
            <button class="primary-button" type="submit" form="create-order-form" :disabled="createOperationPending">{{ createOperationPending ? "创建中" : "创建订单" }}</button>
          </template>
        </footer>
      </aside>
      <div
        v-if="crmProjectPickerOpen && !selectedCrmProjectId && crmProjectOptionsStyle.top"
        id="crm-project-options"
        class="crm-project-options crm-project-options-portal"
        :style="crmProjectOptionsStyle"
        role="listbox"
        aria-label="CRM商机"
        @scroll.passive="handleCrmProjectOptionsScroll"
        @pointerdown.stop
      >
        <button v-for="(project, index) in filteredCrmProjects" :key="crmProjectId(project) || `crm-project-${index}`" type="button" role="option" :id="`crm-project-option-${index}`" :aria-selected="crmProjectId(project) === String(selectedCrmProjectId)" :class="{ highlighted: index === crmHighlightedIndex, selected: crmProjectId(project) === String(selectedCrmProjectId) }" @mouseenter="crmHighlightedIndex = index" @mousedown.prevent @click="chooseCrmProject(project)">
          <span><strong>{{ project.name || crmProjectId(project) }}</strong><span class="crm-project-meta"><span>{{ project.owner || '未分配' }}</span><span>{{ project.customerName || project.customer_name || '未登记' }}</span></span></span>
          <span class="crm-project-option-check"><Check v-if="crmProjectId(project) === String(selectedCrmProjectId)" /></span>
        </button>
        <p v-if="!filteredCrmProjects.length" class="crm-project-empty">{{ crmProjectLoading ? '正在读取CRM商机...' : '没有匹配的CRM商机' }}</p>
        <p v-else-if="crmProjectLoading" class="crm-project-loading-more">正在加载更多...</p>
        <p v-else-if="crmProjectHasNext" class="crm-project-loading-more">下拉加载更多</p>
      </div>
      <div
        v-if="productCodePickerOpen && productCodeOptionsStyle.top && productPickerAllowed(productCodePickerMode)"
        ref="productCodePicker"
        id="product-code-options"
        class="product-code-picker product-code-picker-portal"
        :style="productCodeOptionsStyle"
        role="listbox"
        aria-label="产品库搜索结果"
        @scroll.passive="handleProductCodeOptionsScroll"
        @pointerdown.stop
      >
        <button
          v-for="(item, itemIndex) in productCodeItems"
          :key="productCatalogIdentity(item) || `${catalogCode(item)}-${itemIndex}`"
          type="button"
          class="product-code-picker-row"
          :class="{ active: itemIndex === productCodeHighlightedIndex }"
          role="option"
          :id="`product-code-option-${itemIndex}`"
          :aria-selected="itemIndex === productCodeHighlightedIndex"
          @mouseenter="productCodeHighlightedIndex = itemIndex"
          @mousedown.prevent
          @click="selectCatalogProduct(item)"
        >
          <span class="product-code-picker-main">
            <strong>{{ catalogCode(item) || '无金蝶代码' }}</strong>
            <small>{{ catalogName(item) }}</small>
          </span>
          <span class="product-code-picker-detail">
            <span>{{ catalogSpecification(item) || '暂无规格' }}</span>
            <span>{{ catalogUnit(item) || '未设置单位' }}</span>
            <span>{{ item.product_brand || '未设置品牌' }}</span>
          </span>
        </button>
        <p v-if="!productCodeItems.length" class="product-code-picker-empty">{{ productCodeLoading ? '正在搜索产品库...' : '没有匹配的产品' }}</p>
        <p v-else-if="productCodeLoading" class="product-code-picker-loading">正在加载...</p>
        <p v-else-if="productCodeHasNext" class="product-code-picker-loading">下拉加载更多</p>
      </div>
      <InternalProductCatalogDialog
        :open="productCatalogOpen"
        :existing-product-ids="existingCatalogProductIdentities"
        @add="addCatalogProducts"
        @close="productCatalogOpen = false"
      />
      <ContractPreviewDialog
        ref="previewRef"
        :open="previewOpen"
        title="合同草稿预览"
        :order="previewOrder"
        :contract="previewContract"
        filename="生产订单合同草稿"
        @close="previewOpen = false"
      />
      <ContractExportDialog
        :open="exportOpen"
        title="合同草稿导出"
        :order="previewOrder"
        :contract="previewContract"
        @close="exportOpen = false"
        @confirm="confirmContractExport"
      />
      <ModalDialog
        v-if="feeBudgetTarget"
        :title="`${feeBudgetTarget.name || '费用'}预算计算`"
        wide
        @close="closeContractFeeBudget"
      >
        <div class="fee-budget-board" data-ai-component="contract-fee-budget-calculator">
          <div class="fee-budget-input-grid">
            <label v-if="feeBudgetMode === 'transport'"><span>运输距离（公里）</span><input v-model.number="feeBudgetDraft.distance" type="number" min="0" step="0.01" aria-label="运输距离（公里）" /></label>
            <label v-if="feeBudgetMode === 'transport'"><span>每公里单价（元/公里）</span><input v-model.number="feeBudgetDraft.kmPrice" type="number" min="0" step="0.01" aria-label="每公里单价" /></label>
            <label v-if="feeBudgetMode === 'unload' || feeBudgetMode === 'stairs'"><span>{{ feeBudgetUnitLabel(feeBudgetMode) }}</span><input v-model.number="feeBudgetDraft.unitPrice" type="number" min="0" step="0.01" aria-label="体积单价" /></label>
            <label v-if="feeBudgetMode === 'debug'"><span>上门调试差旅费（元）</span><input v-model.number="feeBudgetDraft.travelFee" type="number" min="0" step="0.01" aria-label="上门调试差旅费" /></label>
            <label v-if="feeBudgetMode === 'manual'"><span>预算金额（元）</span><input v-model.number="feeBudgetDraft.manualAmount" type="number" min="0" step="0.01" aria-label="手工预算金额" /></label>
          </div>
          <div class="fee-budget-summary" aria-live="polite">
            <span>体积合计 <strong>{{ Number(feeBudgetCalculation?.totalVolume || 0).toFixed(3) }} m³</strong></span>
            <span>重量合计 <strong>{{ Number(feeBudgetCalculation?.totalWeight || 0).toFixed(2) }} kg</strong></span>
            <span>预算金额 <strong>{{ formatMoney(feeBudgetCalculation?.amount || 0) }}</strong></span>
          </div>
          <div v-if="feeBudgetRows.length" class="table-scroll fee-budget-table-wrap">
            <table class="data-table compact fee-budget-table">
              <thead><tr><th>产品</th><th>数量</th><th>单件体积（m³）</th><th v-if="feeBudgetMode === 'transport'">单件重量（kg）</th><th v-if="feeBudgetMode === 'install' || feeBudgetMode === 'debug'">服务单价（元/{{ feeBudgetRows[0]?.unit || '件' }}）</th><th>小计</th><th>来源</th></tr></thead>
              <tbody>
                <tr v-for="row in feeBudgetRows" :key="row.lineId">
                  <td><strong>{{ productNameForFeeRow(row) }}</strong><small>{{ row.line.productCode || row.line.productNo || '无编码' }}</small></td>
                  <td>{{ row.quantity }} {{ row.unit }}</td>
                  <td><input v-model.number="feeBudgetTemp(row).volume" type="number" min="0" step="0.001" :aria-label="`${productNameForFeeRow(row)}单件体积`" /></td>
                  <td v-if="feeBudgetMode === 'transport'"><input v-model.number="feeBudgetTemp(row).weight" type="number" min="0" step="0.01" :aria-label="`${productNameForFeeRow(row)}单件重量`" /></td>
                  <td v-if="feeBudgetMode === 'install' || feeBudgetMode === 'debug'"><input v-model.number="feeBudgetTemp(row)[feeBudgetMode === 'debug' ? 'debugUnitPrice' : 'installUnitPrice']" type="number" min="0" step="0.01" :aria-label="`${productNameForFeeRow(row)}服务单价`" /></td>
                  <td>{{ formatMoney((feeBudgetMode === 'install' || feeBudgetMode === 'debug') ? row.serviceSubtotal : feeBudgetMode === 'transport' ? row.volumeSubtotal : row.volumeSubtotal) }}</td>
                  <td><small>{{ (feeBudgetMode === 'install' || feeBudgetMode === 'debug') ? feeBudgetSourceText(row) : (row.missingVolume ? '临时输入或默认值' : '来自产品资料') }}</small></td>
                </tr>
              </tbody>
            </table>
          </div>
          <p class="fee-budget-formula" data-ai-status="fee-budget-formula">{{ feeBudgetCalculation?.formulaDetail || '请输入计算参数' }}</p>
        </div>
        <template #footer>
          <button class="secondary-button" type="button" @click="closeContractFeeBudget">取消</button>
          <button class="primary-button" type="button" @click="saveContractFeeBudget"><Calculator /> 回填预算</button>
        </template>
      </ModalDialog>
      <ModalDialog
        v-if="crmLockConfirmAction"
        :title="crmLockConfirmAction === 'lock' ? '锁定 CRM 商机' : '解除 CRM 商机锁定'"
        :busy="crmLockPending"
        elevated
        @close="closeCrmProjectLockConfirm"
      >
        <div class="form-stack">
          <p v-if="crmLockError" class="inline-alert is-error" role="alert">{{ crmLockError }}</p>
          <p>{{ crmLockConfirmAction === 'lock' ? '锁定后，该 CRM 商机将不能继续创建新的生产订单。确认锁定？' : '解除锁定后，该 CRM 商机可以继续创建生产订单。确认解除？' }}</p>
        </div>
        <template #footer>
          <button class="secondary-button" type="button" autofocus :disabled="crmLockPending" @click="closeCrmProjectLockConfirm">取消</button>
          <button class="primary-button" type="button" :disabled="crmLockPending" @click="confirmCrmProjectLockChange">{{ crmLockPending ? '处理中' : '确认' }}</button>
        </template>
      </ModalDialog>
    </div>
  </Teleport>
  <UnsavedChangesDialog
    :open="discardDraftOpen"
    title="是否放弃新增订单"
    message="当前订单草稿尚未创建，离开后已填写的内容不会保留。"
    fallback-focus-selector="[data-ai-action='orders.create']"
    @cancel="continueEditingDraft"
    @confirm="confirmDiscardDraft"
  />
</template>

<style scoped>
.contract-workflow {
  --contract-border: #dbe3ee;
  --contract-border-strong: #cbd8e6;
  --contract-surface: #ffffff;
  --contract-muted: #64748b;
  --contract-ink: #0f172a;
  --contract-accent: #2563eb;
  display: grid;
  gap: 10px;
  min-width: 0;
}

.contract-stage-header:focus-visible,
.contract-stage-actions button:focus-visible {
  position: relative;
  z-index: 1;
  outline: 2px solid #60a5fa;
  outline-offset: -2px;
}

.contract-stage-card {
  min-width: 0;
  overflow: hidden;
  border: 1px solid #b8c8da;
  border-radius: 8px;
  background: var(--contract-surface);
  box-shadow: 0 2px 5px rgb(15 23 42 / 8%);
}

.contract-stage-card.has-validation-error {
  border-color: #dc2626;
  box-shadow: 0 0 0 1px rgb(220 38 38 / 12%);
}

.contract-stage-validation {
  margin: 0 0 10px;
  border: 1px solid #fecaca;
  border-radius: 6px;
  background: #fef2f2;
  padding: 8px 10px;
  color: #b91c1c;
  font-size: 12px;
  line-height: 1.45;
}

.contract-stage-card.complete {
  border-color: #bbf7d0;
  box-shadow: 0 1px 3px rgb(22 163 74 / 8%);
}

.contract-stage-header {
  display: grid;
  width: 100%;
  min-height: 68px;
  grid-template-columns: max-content minmax(0, 1fr) max-content 18px;
  align-items: center;
  gap: 10px;
  border: 0;
  border-bottom: 1px solid #c7d5e4;
  background: #f8fafc;
  color: var(--contract-ink);
  padding: 10px 13px;
  text-align: left;
}

.contract-stage-card.complete .contract-stage-header {
  background: #f8fffb;
}

.contract-stage-header:hover {
  background: #f1f5f9;
}

.contract-stage-card.complete .contract-stage-header:hover {
  background: #f0fdf4;
}

.contract-stage-number {
  display: inline-flex;
  width: 30px;
  height: 30px;
  flex: 0 0 30px;
  align-items: center;
  justify-content: center;
  border: 1px solid #bfdbfe;
  border-radius: 50%;
  background: #eff6ff;
  color: #1d4ed8;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  font-weight: 800;
  line-height: 1;
}

.contract-stage-card.complete .contract-stage-number {
  border-color: #86efac;
  background: #dcfce7;
  color: #15803d;
}

.contract-stage-header-copy {
  display: block;
  min-width: 0;
}

.contract-stage-header-copy strong {
  overflow: hidden;
  color: var(--contract-ink);
  font-size: 13px;
  font-weight: 800;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.contract-stage-header > svg {
  width: 17px;
  height: 17px;
  color: #94a3b8;
  transition: transform 140ms ease;
}

.contract-stage-header > svg.rotated {
  transform: rotate(180deg);
}

.contract-stage-state {
  display: inline-flex;
  min-height: 22px;
  align-items: center;
  border: 1px solid #fde68a;
  border-radius: 999px;
  background: #fffbeb;
  color: #a16207;
  padding: 2px 8px;
  font-size: 10px;
  font-weight: 800;
  white-space: nowrap;
}

.contract-stage-state.is-complete {
  border-color: #bbf7d0;
  background: #f0fdf4;
  color: #15803d;
}

.contract-stage-body {
  display: grid;
  gap: 12px;
  min-width: 0;
  background: #fff;
  padding: 13px;
}

.contract-stage-body .form-grid label > span,
.contract-stage-body .contract-clause-grid label > span,
.contract-stage-body .contract-archive-grid label > span {
  color: #475569;
  font-size: 11px;
  font-weight: 700;
  line-height: 1.35;
}

.contract-stage-body .form-grid label > input:not([type="checkbox"]):not([type="file"]),
.contract-stage-body .form-grid label > select,
.contract-stage-body .form-grid label > .suffix-input > input,
.contract-stage-body .form-grid label > .joined-inputs > input {
  height: 34px;
  min-height: 34px;
  border-radius: 6px;
  padding-inline: 9px;
  font-size: 12px;
}

.contract-stage-body .form-grid label > input:not([type="checkbox"]):not([type="file"]):focus,
.contract-stage-body .form-grid label > select:focus,
.contract-stage-body .form-grid label > .suffix-input > input:focus,
.contract-stage-body .form-grid label > .joined-inputs > input:focus {
  border-color: #60a5fa;
  box-shadow: 0 0 0 2px rgb(59 130 246 / 14%);
  outline: 0;
}

.contract-delivery-grid textarea {
  min-height: 72px;
  resize: vertical;
}

.contract-stage-body .contract-delivery-grid .contract-delivery-readonly {
  border-color: #e2e8f0;
  background: #f8fafc;
  color: #475569;
  cursor: default;
  font-variant-numeric: tabular-nums;
  font-weight: 700;
}

.stage-opportunity-row .crm-project-combobox > input {
  height: 34px;
  min-height: 34px;
  border-radius: 6px;
  font-size: 12px;
}

.contract-stage-body :deep(.crm-customer-label) {
  font-size: 11px;
}

.contract-stage-body :deep(.crm-customer-combobox > input) {
  height: 34px;
  border-radius: 6px;
  font-size: 12px;
}

.contract-stage-body :deep(.crm-customer-search-icon) {
  top: 9px;
}

.contract-stage-body :deep(.crm-customer-clear),
.contract-stage-body :deep(.crm-customer-toggle) {
  top: 3px;
}

.customer-business-section {
  display: grid;
  min-width: 0;
  gap: 10px;
  border-top: 1px solid #e2e8f0;
  padding-top: 12px;
}

.customer-business-header {
  display: flex;
  min-width: 0;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.customer-business-header h3 {
  margin: 0;
  color: #334155;
  font-size: 12px;
  font-weight: 800;
  letter-spacing: 0;
}

.customer-business-actions {
  display: flex;
  min-height: 30px;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
}

.customer-business-actions button,
.customer-business-status {
  display: inline-flex;
  min-height: 30px;
  align-items: center;
  justify-content: center;
  gap: 5px;
  border-radius: 6px;
  padding: 4px 9px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0;
  line-height: 1;
}

.customer-business-actions button {
  border: 1px solid #cbd5e1;
  background: #fff;
  color: #475569;
}

.customer-business-actions button:hover:not(:disabled) {
  border-color: #93c5fd;
  background: #eff6ff;
  color: #1d4ed8;
}

.customer-business-actions button:focus-visible {
  outline: 2px solid #60a5fa;
  outline-offset: 2px;
}

.customer-business-actions button:disabled {
  cursor: wait;
  opacity: 0.6;
}

.customer-business-actions .customer-business-save {
  border-color: #2563eb;
  background: #2563eb;
  color: #fff;
}

.customer-business-actions .customer-business-save:hover:not(:disabled) {
  border-color: #1d4ed8;
  background: #1d4ed8;
  color: #fff;
}

.customer-business-actions svg,
.customer-business-status svg {
  width: 14px;
  height: 14px;
}

.customer-business-status {
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  color: #64748b;
}

.customer-business-grid {
  display: grid;
  min-width: 0;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 9px 10px;
}

.customer-business-grid label {
  display: grid;
  min-width: 0;
  gap: 5px;
}

.customer-business-grid label > span {
  color: #64748b;
  font-size: 11px;
  font-weight: 700;
  line-height: 1.35;
}

.customer-business-grid input,
.customer-business-grid textarea {
  width: 100%;
  min-width: 0;
  min-height: 36px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  background: #fff;
  color: #1e293b;
  padding: 8px 9px;
  font: inherit;
  font-size: 12px;
  letter-spacing: 0;
  line-height: 1.35;
}

.customer-business-grid textarea {
  resize: vertical;
}

.customer-business-grid input[readonly],
.customer-business-grid textarea[readonly],
.customer-business-grid input:disabled,
.customer-business-grid textarea:disabled {
  border-color: #e2e8f0;
  background: #f8fafc;
  color: #475569;
}

.customer-business-grid input:focus,
.customer-business-grid textarea:focus {
  border-color: #60a5fa;
  box-shadow: 0 0 0 2px rgb(59 130 246 / 14%);
  outline: 0;
}

.customer-business-error {
  margin: 0;
  color: #b91c1c;
  font-size: 11px;
  font-weight: 650;
}

.contract-context-summary {
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
  flex-wrap: wrap;
  border-top: 1px solid #eef3f8;
  padding-top: 10px;
}

.contract-context-summary .source-chip.is-warning {
  border-color: #fde68a;
  background: #fffbeb;
  color: #a16207;
}

.contract-total-summary {
  display: flex;
  min-height: 44px;
  align-items: center;
  justify-content: flex-end;
  gap: 17px;
  flex-wrap: wrap;
  border-left: 3px solid var(--contract-accent);
  background: #eff6ff;
  color: var(--contract-muted);
  padding: 8px 11px;
  font-size: 11px;
}

.contract-total-summary strong {
  margin-left: 3px;
  color: #1d4ed8;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}

.contract-total-summary strong.is-negative {
  color: #b91c1c;
}

.contract-fee-table {
  display: grid;
  overflow-x: auto;
  overscroll-behavior-inline: contain;
  border: 1px solid var(--contract-border-strong);
  background: var(--contract-border-strong);
}

.contract-fee-row {
  --contract-fee-name-width: 112px;
  --contract-fee-owner-width: 148px;
  --contract-fee-budget-width: 188px;
  display: grid;
  min-width: 728px;
  grid-template-columns: var(--contract-fee-name-width) var(--contract-fee-owner-width) var(--contract-fee-budget-width) minmax(280px, 1fr);
  align-items: center;
  gap: 1px;
  background: var(--contract-border-strong);
}

.contract-fee-row > * {
  min-width: 0;
  min-height: 43px;
  border: 0;
  border-radius: 0;
  background: #fff;
  padding: 4px 7px;
}

.contract-fee-row-head {
  min-height: 35px;
  align-items: center;
  background: #f1f5f9;
  color: #475569;
  font-size: 10px;
  font-weight: 800;
}

.contract-fee-row-head > * {
  min-height: 35px;
  display: flex;
  align-items: center;
  background: #f1f5f9;
}

.contract-fee-row label {
  display: flex;
  align-items: center;
}

.contract-fee-name {
  display: flex;
  align-items: center;
  color: #334155;
  font-size: 12px;
  font-weight: 700;
  white-space: nowrap;
}

.contract-fee-row input,
.contract-fee-row select {
  width: 100%;
  min-width: 0;
  height: 34px;
}

.contract-fee-summary {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 14px;
  color: var(--contract-muted);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}

.contract-fee-budget-cell {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 34px;
  align-items: center;
  gap: 5px;
}

.contract-fee-budget-cell .icon-button {
  width: 34px;
  min-width: 34px;
  height: 34px;
  padding: 0;
}

.fee-budget-board {
  display: grid;
  gap: 12px;
}

.fee-budget-input-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.fee-budget-input-grid label {
  display: grid;
  min-width: 0;
  gap: 5px;
}

.fee-budget-input-grid label > span {
  color: #475569;
  font-size: 11px;
  font-weight: 700;
}

.fee-budget-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  border: 1px solid #dbeafe;
  background: #f8fbff;
  color: #475569;
  padding: 9px 11px;
  font-size: 11px;
}

.fee-budget-summary strong {
  margin-left: 3px;
  color: #1d4ed8;
  font-variant-numeric: tabular-nums;
}

.fee-budget-table-wrap {
  max-height: 360px;
  overflow: auto;
}

.fee-budget-table input {
  width: 100%;
  min-width: 88px;
}

.fee-budget-table td,
.fee-budget-table th {
  vertical-align: middle;
}

.fee-budget-table td small {
  display: block;
  margin-top: 2px;
  color: #64748b;
  font-size: 10px;
  line-height: 1.35;
}

.fee-budget-formula {
  margin: 0;
  border-left: 3px solid #2563eb;
  background: #eff6ff;
  color: #1e3a8a;
  padding: 9px 11px;
  font-size: 11px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.contract-payment-mode {
  width: fit-content;
}

.payment-detail-grid {
  align-items: end;
}

.suffix-input {
  position: relative;
  display: flex;
  min-width: 0;
  align-items: center;
}

.suffix-input input {
  width: 100%;
  padding-right: 28px;
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.suffix-input > span {
  position: absolute;
  right: 10px;
  color: #64748b;
  font-size: 11px;
  pointer-events: none;
}

.payment-amount-read {
  display: grid;
  min-height: 58px;
  align-content: center;
  gap: 3px;
  border: 1px solid #dbeafe;
  background: #f8fbff;
  padding: 7px 10px;
}

.payment-amount-read span {
  color: var(--contract-muted);
  font-size: 10px;
}

.payment-amount-read strong {
  color: #1d4ed8;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}

.contract-clause-grid,
.contract-archive-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}

.contract-clause-grid label,
.contract-archive-grid label {
  display: grid;
  min-width: 0;
  gap: 5px;
}

.contract-clause-grid label > span,
.contract-archive-grid label > span {
  color: #475569;
  font-size: 10px;
  font-weight: 750;
}

.contract-clause-grid textarea {
  min-height: 82px;
  resize: vertical;
}

.contract-stage-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
  border-top: 1px solid #eef3f8;
  padding-top: 10px;
}

.checkbox-field {
  display: inline-flex;
  min-height: 34px;
  align-items: center;
  gap: 5px;
  color: #64748b;
  font-size: 10px;
  white-space: nowrap;
}

.checkbox-field input {
  width: 15px;
  height: 15px;
  margin: 0;
  accent-color: var(--contract-accent);
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
}

.stage-opportunity-row {
  display: grid;
  min-width: 0;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  align-items: start;
  gap: 10px;
}

.stage-opportunity-row .crm-opportunity-picker-field {
  grid-column: span 2;
}

.stage-opportunity-error {
  grid-column: 1 / -1;
}

.signing-unit-feedback {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 6px;
  color: #b91c1c;
  font-size: 10px;
  line-height: 1.4;
}

.signing-unit-feedback > span {
  min-width: 0;
  overflow-wrap: anywhere;
}

.signing-unit-feedback .text-button {
  flex: 0 0 auto;
  min-height: 24px;
  padding-inline: 4px;
}

.opportunity-binding-field {
  display: grid;
  min-width: 0;
  gap: 6px;
}

.opportunity-binding-label {
  display: grid;
  min-width: 0;
  justify-items: start;
  gap: 6px;
  cursor: pointer;
}

.opportunity-binding-label > span:first-child,
.crm-opportunity-picker-field > label {
  color: #475569;
  font-size: 11px;
  font-weight: 750;
}

.opportunity-binding-control {
  position: relative;
  display: flex;
  align-items: center;
  gap: 7px;
}

.opportunity-binding-control input {
  position: absolute;
  z-index: 1;
  top: 0;
  left: 0;
  width: 38px;
  height: 22px;
  margin: 0;
  cursor: pointer;
  opacity: 0;
}

.opportunity-binding-track {
  position: relative;
  display: block;
  width: 38px;
  height: 22px;
  flex: 0 0 38px;
  border: 1px solid #cbd5e1;
  border-radius: 999px;
  background: #e2e8f0;
  pointer-events: none;
  transition: border-color 140ms ease, background-color 140ms ease;
}

.opportunity-binding-track > span {
  position: absolute;
  top: 2px;
  left: 2px;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: #fff;
  box-shadow: 0 1px 3px rgb(15 23 42 / 24%);
  transition: transform 140ms ease;
}

.opportunity-binding-control input:checked + .opportunity-binding-track {
  border-color: #2563eb;
  background: #2563eb;
}

.opportunity-binding-control input:checked + .opportunity-binding-track > span {
  transform: translateX(16px);
}

.opportunity-binding-control input:focus-visible + .opportunity-binding-track {
  outline: 2px solid #60a5fa;
  outline-offset: 2px;
}

.opportunity-binding-state {
  min-width: 36px;
  color: #475569;
  font-size: 10px;
  font-weight: 750;
  pointer-events: none;
}

.crm-opportunity-picker-field {
  display: grid;
  min-width: 0;
  gap: 6px;
}

@media (max-width: 980px) {
  .customer-business-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .contract-clause-grid,
  .contract-archive-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 640px) {
  .customer-business-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .customer-business-header {
    align-items: flex-start;
  }

  .customer-business-actions button,
  .customer-business-status {
    min-height: 40px;
  }

  .contract-fee-row {
    --contract-fee-name-width: 82px;
    --contract-fee-owner-width: 112px;
    --contract-fee-budget-width: 144px;
    min-width: 558px;
    grid-template-columns: var(--contract-fee-name-width) var(--contract-fee-owner-width) var(--contract-fee-budget-width) minmax(220px, 1fr);
  }

  .contract-fee-name {
    font-size: 11px;
  }

  .stage-opportunity-row {
    grid-template-columns: minmax(0, 1fr);
  }

  .stage-opportunity-row .crm-opportunity-picker-field,
  .stage-opportunity-error {
    grid-column: auto;
  }

  .opportunity-binding-label {
    min-height: 38px;
  }

  .contract-stage-header {
    grid-template-columns: max-content minmax(0, 1fr) max-content 16px;
    min-height: 62px;
    gap: 8px;
    padding-inline: 10px;
  }

  .contract-stage-number {
    width: 28px;
    height: 28px;
    flex-basis: 28px;
    font-size: 11px;
  }

  .contract-stage-header-copy strong {
    font-size: 12px;
  }

  .contract-stage-body {
    padding: 10px;
  }

  .contract-clause-grid,
  .contract-archive-grid {
    grid-template-columns: 1fr;
  }

  .contract-clause-grid label.span-2,
  .contract-archive-grid label.span-2 {
    grid-column: auto;
  }

  .contract-total-summary {
    justify-content: space-between;
    gap: 8px;
  }

  .contract-stage-actions {
    justify-content: stretch;
  }

  .contract-stage-actions > button {
    flex: 1 1 145px;
  }

  .fee-budget-input-grid {
    grid-template-columns: 1fr;
  }

  .fee-budget-summary {
    display: grid;
    gap: 6px;
  }
}
</style>
