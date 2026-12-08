<script setup>
import { Ban, Calculator, Check, ChevronDown, Download, FileSignature, FileText, Loader2, PackageSearch, Paperclip, Pencil, Plus, RotateCcw, Save, Send, ShieldCheck, ThumbsDown, ThumbsUp, Trash2 } from "@lucide/vue";
import { computed, nextTick, onMounted, reactive, ref, watch } from "vue";

import { productionOrderApi } from "@/api/productionOrderApi";
import ModalDialog from "@/components/ui/ModalDialog.vue";
import StatusBadge from "@/components/ui/StatusBadge.vue";
import ContractPreviewDialog from "@/components/contracts/ContractPreviewDialog.vue";
import ContractExportDialog from "@/components/contracts/ContractExportDialog.vue";
import InternalProductCatalogDialog from "@/components/orders/InternalProductCatalogDialog.vue";
import CrmCustomerPicker from "@/components/orders/CrmCustomerPicker.vue";
import AttachmentUploadField from "@/components/ui/AttachmentUploadField.vue";
import { useBusinessSettings } from "@/composables/useBusinessSettings";
import OrderFormSelect from "@/components/ui/OrderFormSelect.vue";
import { loadLoginSession } from "@/session";
import {
  buildCrmCustomerSnapshot,
  crmCustomerFromRecord,
  crmCustomerId,
  normalizeCrmCustomer,
} from "@/utils/crmCustomer";
import {
  CONTRACT_FEE_NAMES,
  budgetDetailFromCalculation,
  calculateContractFee,
  feeMode,
  normalizedFeeDefaults,
} from "@/utils/contractFeeCalculations";
import "@/components/contracts/contract-stage-editor.css";

const props = defineProps({
  order: { type: Object, required: true },
  role: { type: String, default: "" },
  roles: { type: Array, default: () => [] },
  busy: Boolean,
  readOnly: Boolean,
  mutate: { type: Function, required: true },
});
const localBusy = ref(false);
const operationBusy = computed(() => props.busy || localBusy.value);
const error = ref("");
const errorRef = ref(null);
const contractAction = ref("");
const validationIssue = ref({ key: "", stageId: "", selector: "" });
const contractPanelRef = ref(null);
const { values, loadBusinessSettings } = useBusinessSettings();
const brands = computed(() => values.value.product_brands || []);
const feeOwners = computed(() => values.value.contract_fee_owners || ["客户承担", "我方承担", "费用暂不确定"]);
const productTypes = computed(() => (values.value.contract_product_types || ["标准产品", "定制产品"]).flatMap((label) => {
  if (String(label).includes("标准")) return [{ value: "standard", label }];
  if (String(label).includes("定制")) return [{ value: "custom", label }];
  return [];
}));
const contractFeeBudgetDefaults = computed(() => normalizedFeeDefaults(values.value.contract_fee_budget_defaults));
const productLibraryServiceDefaults = computed(() => (
  values.value.product_library_service_defaults
  && typeof values.value.product_library_service_defaults === "object"
    ? values.value.product_library_service_defaults
    : {}
));
const contract = computed(() => props.order.contract);
const reviews = computed(() => contract.value?.reviews || []);
const contractReviews = computed(() => reviews.value.filter((item) => ["contract", "risk"].includes(item.kind)));
const stageReviews = computed(() => contractReviews.value.filter((item) => item.kind === "contract" && item.stageId !== "final"));
const roleSet = computed(() => new Set([props.role, ...(Array.isArray(props.roles) ? props.roles : [])].filter(Boolean)));
const canEditContract = computed(() => ["sales", "handler", "manager"].some((role) => roleSet.value.has(role)));
const editable = computed(() => !props.readOnly && canEditContract.value && (!contract.value || ["draft", "rejected"].includes(contract.value.status)));
const session = computed(() => loadLoginSession() || {});
const approvalEmployees = ref([]);
const canManageApp = computed(() => Boolean(session.value.canManageApp));
function canHandleTask(task) {
  if (props.readOnly) return false;
  if (canManageApp.value) return true;
  if (task.assigneeId) return String(task.assigneeId) === String(session.value.userId || "");
  return (session.value.businessRoles || []).includes(task.assigneeRole);
}
function canHandleReview(review) { return !props.readOnly && (canManageApp.value || (review?.levels || []).some((level) => (level.tasks || []).some(canHandleTask))); }
const form = reactive({
  contractNo: "",
  contractType: "standard",
  signingUnit: "",
  crmCompanyEntityId: "",
  customerName: "",
  customerContact: "",
  customerPhone: "",
  customerAddress: "",
  customerBusinessInfo: {},
  projectName: "",
  proposedSignDate: "",
  deliveryDate: "",
  paymentTerms: "",
  paymentPercent: 30,
  paymentPlan: {},
  deliveryInfo: {},
  clauses: {},
  internalData: {},
  attachmentsText: "",
  orderAttachmentsText: "",
  lines: [],
  fees: [],
});
const feeBudgetTarget = ref(null);
const feeBudgetDraft = reactive({ distance: "", kmPrice: "", unitPrice: "", travelFee: "", manualAmount: "", temp: {} });
const feeBudgetCalculation = computed(() => (
  feeBudgetTarget.value ? feeBudgetCalculationFor(feeBudgetTarget.value, feeBudgetDraft) : null
));
const feeBudgetMode = computed(() => feeMode(feeBudgetTarget.value?.name));
const feeBudgetRows = computed(() => feeBudgetCalculation.value?.rows || []);
const preorderOpen = ref(false);
const preorderVoidOpen = ref(false);
const contractVoidOpen = ref(false);
const signOpen = ref(false);
const decisionTarget = ref(null);
const addLevelTarget = ref(null);
const returnTarget = ref(null);
const preorderForm = reactive({ reason: "", conclusion: "", proofFilesText: "" });
const voidForm = reactive({ reason: "" });
const signForm = reactive({ signDate: new Date().toISOString().slice(0, 10), signedFilesText: "" });
const decisionForm = reactive({ decision: "approve", note: "" });
const levelForm = reactive({ name: "追加领导审批", approverDescription: "上一级领导", approvalMode: "追加审批", assigneeId: "" });
const returnForm = reactive({ reason: "" });
const selectedCrmCustomer = ref(null);
const crmCustomerDetailLoading = ref(false);
const crmCustomerDetailRequestSequence = ref(0);
const customerBusinessInfoEditing = ref(false);
const customerBusinessInfoSaving = ref(false);
const customerBusinessInfoError = ref("");
const crmCompanyEntities = ref([]);
const crmCompanyEntitiesLoading = ref(false);
const crmCompanyEntitiesLoaded = ref(false);
const crmCompanyEntitiesLoadError = ref("");
const selectedCrmCompanyEntityId = ref("");
const crmCompanyEntityRequestSequence = ref(0);
const formBaseline = ref("");
const previewOpen = ref(false);
const previewRef = ref(null);
const exportOpen = ref(false);
const productPickerOpen = ref(false);
const productPickerTarget = ref(null);
const existingContractProductIdentities = computed(() => form.lines
  .filter((line) => line !== productPickerTarget.value)
  .flatMap((line) => [
  line?.productId,
  line?.productCode,
  line?.customRequirements?.catalogSnapshot?.productId,
  line?.customRequirements?.catalogSnapshot?.kingdeeCode,
  line?.customRequirements?.catalogSnapshot?.productCode,
  ]).map((value) => String(value || "").trim()).filter(Boolean));
const riskCheckOpen = ref(false);
const riskCheckLoading = ref(false);
const riskCheckError = ref("");
const riskCheck = ref(null);
const cancelSubmitOpen = ref(false);

function stableFormSnapshot() {
  return JSON.stringify({
    form,
    customerBusinessInfoDraft,
    crmCustomerId: crmCustomerId(selectedCrmCustomer.value),
    crmCompanyEntityId: selectedCrmCompanyEntityId.value,
  });
}

const hasPendingChanges = computed(() => Boolean(
  editable.value
  && formBaseline.value
  && stableFormSnapshot() !== formBaseline.value
));

function captureFormBaseline() {
  formBaseline.value = stableFormSnapshot();
}

defineExpose({
  hasPendingChanges: () => hasPendingChanges.value,
});
const riskRows = computed(() => {
  const report = riskCheck.value || {};
  return [
    ...(report.customerMissing || []).map((item) => ({ ...item, category: "客户侧内容", status: "需补齐", statusTone: "danger" })),
    ...(report.internalMissing || []).map((item) => ({ ...item, category: "内部内容", status: "归档前补齐", statusTone: "warning" })),
    ...(report.riskItems || []).map((item) => ({
      ...item,
      category: item.label || "合同风险",
      status: item.statusLabel || (item.approved ? "已通过" : "待审批"),
      statusTone: item.approved ? "success" : item.status === "cancelled" ? "muted" : "pending",
      detail: typeof item.details === "object" ? JSON.stringify(item.details) : item.details,
    })),
  ];
});
const stageDefinitions = [
  { id: "type", number: 1, title: "合同类型和签约单位" },
  { id: "basic", number: 2, title: "合同基础信息" },
  { id: "products", number: 3, title: "产品明细" },
  { id: "fees", number: 4, title: "订单辅助费用" },
  { id: "payment", number: 5, title: "付款方式" },
  { id: "delivery", number: 6, title: "发货信息" },
  { id: "clauses", number: 7, title: "格式条款与归档" },
];
const stageOpen = reactive(Object.fromEntries(stageDefinitions.map((stage) => [stage.id, true])));
const contractTypeOptions = [{ value: "standard", label: "标准合同" }, { value: "nonstandard", label: "非标合同" }];
const makeBuyOptions = [{ value: "自制", label: "自制" }, { value: "外购", label: "外购" }];
const customizedOptions = [{ value: "yes", label: "是" }, { value: "no", label: "否" }];
const clauseFields = [{ key: "quality", label: "质量与技术标准" }, { key: "invoice", label: "发票开具" }, { key: "custodySignoff", label: "保管权交接与签收" }, { key: "ownershipTransfer", label: "货物物权交接" }, { key: "breach", label: "违约责任" }, { key: "forceMajeure", label: "不可抗力声明" }, { key: "dispute", label: "纠纷解决方式" }, { key: "other", label: "其他约定" }];
const customerBusinessFields = [
  { key: "fullName", label: "客户全称", ai: "crm-customer-business-full-name" },
  { key: "taxNumber", label: "税号", ai: "crm-customer-business-tax-number" },
  { key: "bankName", label: "开户行", ai: "crm-customer-business-bank-name" },
  { key: "bankAccount", label: "账号", ai: "crm-customer-business-bank-account" },
  { key: "businessAddress", label: "地址", ai: "crm-customer-business-address", multiline: true },
  { key: "businessPhone", label: "电话", ai: "crm-customer-business-phone" },
];
const customerBusinessInfoDraft = reactive(Object.fromEntries(customerBusinessFields.map((field) => [field.key, ""])));

function emptyCustomerBusinessInfo() {
  return Object.fromEntries(customerBusinessFields.map((field) => [field.key, ""]));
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

const signingUnitOptions = computed(() => {
  const options = crmCompanyEntities.value.map((entity) => ({ value: entity.id, label: entity.companyName }));
  const selected = selectedCrmCompanyEntityId.value;
  if (selected && !options.some((item) => item.value === selected) && form.signingUnit) {
    options.unshift({ value: selected, label: `${form.signingUnit}（历史主体）` });
  }
  return options;
});

const signingUnitSelectValue = computed({
  get: () => selectedCrmCompanyEntityId.value,
  set: (value) => {
    const entity = findCrmCompanyEntity(value);
    selectedCrmCompanyEntityId.value = entity?.id || String(value || "").trim();
    form.crmCompanyEntityId = selectedCrmCompanyEntityId.value;
    if (entity) form.signingUnit = entity.companyName;
  },
});

function signingUnitProfile(unit) {
  const entity = findCrmCompanyEntity(selectedCrmCompanyEntityId.value || unit);
  if (entity) {
    const fullName = entity.companyName;
    return {
      source: "crm",
      category: entity.category,
      fullName,
      title: "销售合同",
      taxNo: entity.taxNumber,
      bank: entity.bankName,
      account: entity.bankAccount,
      bankLine: [fullName ? `账户名：${fullName}` : "", entity.bankName ? `开户行：${entity.bankName}` : "", entity.bankAccount ? `账号：${entity.bankAccount}` : ""].filter(Boolean).join("；"),
      deliveryLeadTime: "",
      productMode: "standard",
      crmCompanyEntityId: entity.id,
      address: entity.address,
      phone: entity.phone,
      snapshotAt: new Date().toISOString(),
    };
  }
  const historical = contract.value?.signingUnitProfile;
  if (historical && typeof historical === "object" && String(unit || "").trim() === String(contract.value?.signingUnit || "").trim()) {
    return { ...historical };
  }
  return {
    fullName: String(unit || "").trim(),
    title: "销售合同",
    taxNo: "",
    bank: "",
    account: "",
    bankLine: "",
    deliveryLeadTime: "",
    productMode: "standard",
  };
}

async function loadCrmCompanyEntities({ force = false } = {}) {
  if (crmCompanyEntitiesLoading.value || (crmCompanyEntitiesLoaded.value && !force)) return;
  const snapshotBeforeLoad = stableFormSnapshot();
  const baselineBeforeLoad = formBaseline.value;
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
        if (!entity || seen.has(entity.id)) return false;
        seen.add(entity.id);
        return true;
      });
    crmCompanyEntitiesLoaded.value = true;
    const current = findCrmCompanyEntity(form.crmCompanyEntityId || form.signingUnit);
    const fallback = current || (!contract.value ? crmCompanyEntities.value[0] : null);
    const formUnchangedDuringLoad = (!baselineBeforeLoad || snapshotBeforeLoad === baselineBeforeLoad)
      && stableFormSnapshot() === snapshotBeforeLoad;
    if (fallback && form.contractType === "standard" && formUnchangedDuringLoad) {
      selectedCrmCompanyEntityId.value = fallback.id;
      form.crmCompanyEntityId = fallback.id;
      form.signingUnit = fallback.companyName;
      nextTick(captureFormBaseline);
    }
  } catch (reason) {
    if (sequence !== crmCompanyEntityRequestSequence.value) return;
    crmCompanyEntitiesLoadError.value = reason instanceof Error ? reason.message : "CRM 我司主体读取失败";
  } finally {
    if (sequence === crmCompanyEntityRequestSequence.value) crmCompanyEntitiesLoading.value = false;
  }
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

function syncCustomerBusinessInfo(customer, { finishEditing = true } = {}) {
  const next = customerBusinessInfoFrom(customer);
  form.customerBusinessInfo = next;
  if (finishEditing) {
    Object.assign(customerBusinessInfoDraft, next);
    customerBusinessInfoEditing.value = false;
  }
  customerBusinessInfoError.value = "";
}

async function loadCrmCustomerDetail(customer) {
  const normalized = normalizeCrmCustomer(customer);
  const customerId = crmCustomerId(normalized);
  if (!customerId) return null;
  const snapshotBeforeLoad = stableFormSnapshot();
  const baselineBeforeLoad = formBaseline.value;
  const sequence = crmCustomerDetailRequestSequence.value + 1;
  crmCustomerDetailRequestSequence.value = sequence;
  crmCustomerDetailLoading.value = true;
  customerBusinessInfoError.value = "";
  try {
    const response = await productionOrderApi.crmCustomer(customerId);
    if (sequence !== crmCustomerDetailRequestSequence.value || crmCustomerId(selectedCrmCustomer.value) !== customerId) return null;
    const detail = normalizeCrmCustomer(response?.item || response);
    if (!detail) throw new Error("CRM 客户详情格式不正确");
    const formUnchangedDuringLoad = (!baselineBeforeLoad || snapshotBeforeLoad === baselineBeforeLoad)
      && stableFormSnapshot() === snapshotBeforeLoad;
    selectedCrmCustomer.value = normalizeCrmCustomer({ ...normalized, ...detail });
    form.customerName = selectedCrmCustomer.value?.name || form.customerName;
    syncCustomerBusinessInfo(selectedCrmCustomer.value);
    if (formUnchangedDuringLoad) nextTick(captureFormBaseline);
    return selectedCrmCustomer.value;
  } catch (reason) {
    if (sequence === crmCustomerDetailRequestSequence.value) {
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
  if (!stageEditable("basic") || selectedCrmCustomer.value?.canEdit !== true || crmCustomerDetailLoading.value) return;
  Object.assign(customerBusinessInfoDraft, emptyCustomerBusinessInfo(), form.customerBusinessInfo || {});
  customerBusinessInfoError.value = "";
  customerBusinessInfoEditing.value = true;
  nextTick(() => contractPanelRef.value?.querySelector("[data-ai-field='crm-customer-business-full-name']")?.focus({ preventScroll: true }));
}

function updateCustomerBusinessInfoDraft(key, value) {
  if (!customerBusinessInfoEditing.value || !customerBusinessFields.some((field) => field.key === key)) return;
  customerBusinessInfoDraft[key] = String(value ?? "");
}

function cancelCustomerBusinessInfoEdit() {
  Object.assign(customerBusinessInfoDraft, emptyCustomerBusinessInfo(), form.customerBusinessInfo || {});
  customerBusinessInfoEditing.value = false;
  customerBusinessInfoError.value = "";
}

async function refreshCrmCustomerAfterConflict(customerId) {
  try {
    const response = await productionOrderApi.crmCustomer(customerId);
    if (crmCustomerId(selectedCrmCustomer.value) !== customerId) return false;
    const latest = normalizeCrmCustomer(response?.item || response);
    if (!latest) return false;
    selectedCrmCustomer.value = normalizeCrmCustomer({ ...selectedCrmCustomer.value, ...latest });
    form.customerBusinessInfo = customerBusinessInfoFrom(selectedCrmCustomer.value);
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
    selectedCrmCustomer.value = normalizeCrmCustomer({ ...selectedCrmCustomer.value, ...saved });
    syncCustomerBusinessInfo(selectedCrmCustomer.value);
    return true;
  } catch (reason) {
    const message = reason instanceof Error ? reason.message : "客户工商信息保存失败";
    if (reason?.code === "REVISION_CONFLICT") {
      const refreshed = await refreshCrmCustomerAfterConflict(customerId);
      customerBusinessInfoError.value = refreshed ? `${message}；已读取最新资料，请确认后再次保存` : message;
    } else {
      customerBusinessInfoError.value = message;
    }
    return false;
  } finally {
    customerBusinessInfoSaving.value = false;
  }
}

const productTotals = computed(() => form.lines.reduce((total, line) => ({
  amount: total.amount + Number(line.quantity || 0) * Number(line.unitPrice || 0),
  cost: total.cost + Number(line.quantity || 0) * Number(line.costPrice || 0),
}), { amount: 0, cost: 0 }));
const supplierFeeTotal = computed(() => form.fees.reduce((total, fee) => (
  /我方|供方/.test(String(fee.owner || "")) ? total + Number(fee.amount || 0) : total
), 0));
const contractGrossProfit = computed(() => productTotals.value.amount - productTotals.value.cost - supplierFeeTotal.value);
const contractGrossMargin = computed(() => (productTotals.value.amount > 0 ? contractGrossProfit.value / productTotals.value.amount * 100 : 0));
const contractStandardLeadDays = computed(() => Math.max(0, ...form.lines.map((line) => Number(line.standardLeadDays || 0))));

function formatMoney(value) {
  return `¥${Number(value || 0).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function contractFeeDescription(fee) {
  return String(fee?.note || fee?.budgetDetail?.formulaDetail || "");
}

function updateContractFeeDescription(fee, value) {
  if (!fee) return;
  const text = String(value || "");
  if (!fee.budgetDetail || typeof fee.budgetDetail !== "object") fee.budgetDetail = {};
  fee.budgetDetail.formulaDetail = text;
  fee.note = text;
  markFeeManual(fee);
}

function toggleStage(stageId) {
  stageOpen[stageId] = !stageOpen[stageId];
}

function revealContractTarget() {
  nextTick(() => {
    const issue = validationIssue.value || {};
    const stage = issue.stageId ? contractPanelRef.value?.querySelector(`[data-ai-stage="${issue.stageId}"]`) : null;
    const requested = issue.selector
      ? stage?.querySelector(issue.selector) || contractPanelRef.value?.querySelector(issue.selector)
      : null;
    const target = requested?.matches?.(":disabled") ? errorRef.value : requested || errorRef.value;
    if (!target) return;

    const horizontalViewport = target.closest?.(".order-product-subform-viewport");
    if (horizontalViewport) {
      const viewportRect = horizontalViewport.getBoundingClientRect();
      const targetRect = target.getBoundingClientRect();
      const padding = 12;
      if (targetRect.left < viewportRect.left + padding) horizontalViewport.scrollLeft += targetRect.left - viewportRect.left - padding;
      else if (targetRect.right > viewportRect.right - padding) horizontalViewport.scrollLeft += targetRect.right - viewportRect.right + padding;
    }

    const detailScroll = contractPanelRef.value?.closest(".detail-scroll");
    if (detailScroll) {
      const scrollRect = detailScroll.getBoundingClientRect();
      const targetRect = target.getBoundingClientRect();
      const padding = 16;
      if (targetRect.top < scrollRect.top + padding) detailScroll.scrollTop += targetRect.top - scrollRect.top - padding;
      else if (targetRect.bottom > scrollRect.bottom - padding) detailScroll.scrollTop += targetRect.bottom - scrollRect.bottom + padding;
    }
    target.focus?.({ preventScroll: true });
  });
}

function contractValidationFailure(message, { key = "", stageId = "", selector = "" } = {}) {
  error.value = message;
  validationIssue.value = { key, stageId, selector };
  if (stageId in stageOpen) stageOpen[stageId] = true;
  revealContractTarget();
  return false;
}

function validateContractForm() {
  error.value = "";
  validationIssue.value = { key: "", stageId: "", selector: "" };
  if (props.order.orderType !== "internal" && !crmCustomerId(selectedCrmCustomer.value || crmCustomerFromRecord(props.order))) {
    return contractValidationFailure("请选择 CRM 客户", { key: "customer", stageId: "basic", selector: "[data-ai-field='crm-customer-search']" });
  }
  if (form.contractType === "standard" && crmCompanyEntitiesLoading.value) {
    return contractValidationFailure("正在读取 CRM 我司主体，请稍后再试", { key: "signingUnit", stageId: "type", selector: "[data-ai-field='contract-signing-unit']" });
  }
  if (form.contractType === "standard" && !selectedCrmCompanyEntityId.value) {
    return contractValidationFailure("请选择 CRM 我司主体", { key: "signingUnit", stageId: "type", selector: "[data-ai-field='contract-signing-unit']" });
  }
  if (!String(form.proposedSignDate || "").trim()) {
    return contractValidationFailure("请选择签订日期", { key: "signDate", stageId: "basic", selector: "[data-ai-field='contract-sign-date']" });
  }
  if (!String(form.projectName || "").trim()) {
    return contractValidationFailure("请输入项目名称", { key: "projectName", stageId: "basic", selector: "[data-ai-field='contract-project-name']" });
  }
  if (!form.lines.length) {
    return contractValidationFailure("请至少添加一个产品", { key: "products", stageId: "products", selector: "[data-ai-action='contract.product.add']" });
  }
  for (const [index, line] of form.lines.entries()) {
    const row = `[data-ai-row='contract-product-${index + 1}']`;
    if (!String(line.productName || "").trim()) {
      return contractValidationFailure(`第 ${index + 1} 个产品请输入产品名称`, { key: `productName-${index}`, stageId: "products", selector: `${row} [data-ai-field='contract-product-name']` });
    }
    if (!(Number(line.quantity) > 0)) {
      return contractValidationFailure(`第 ${index + 1} 个产品请输入大于 0 的数量`, { key: `quantity-${index}`, stageId: "products", selector: `${row} [data-ai-field='contract-product-quantity']` });
    }
    if (!String(line.unit || "").trim()) {
      return contractValidationFailure(`第 ${index + 1} 个产品请输入单位`, { key: `unit-${index}`, stageId: "products", selector: `${row} [data-ai-field='contract-product-unit']` });
    }
  }
  return true;
}

function localStageComplete(stageId) {
  if (stageId === "type") return Boolean(form.contractType && (form.contractType === "nonstandard" || selectedCrmCompanyEntityId.value));
  if (stageId === "basic") return Boolean(form.proposedSignDate && form.customerName && form.projectName);
  if (stageId === "products") return form.lines.length > 0 && form.lines.every((line) => line.productName && line.unit && Number(line.quantity) > 0 && Number(line.unitPrice) > 0);
  if (stageId === "fees") return form.fees.length === CONTRACT_FEE_NAMES.length && form.fees.every((fee) => fee.owner && fee.amount !== "");
  if (stageId === "payment") return form.paymentPlan?.mode === "standard" || Boolean(String(form.paymentPlan?.manualTerm || "").trim());
  if (stageId === "delivery") return [form.deliveryDate, form.deliveryInfo?.leadTimeText, form.deliveryInfo?.address, form.deliveryInfo?.packageRequirement, form.deliveryInfo?.transportRequirement].every((value) => String(value || "").trim());
  if (stageId === "clauses") return clauseFields.every((field) => String(form.clauses?.[field.key] || "").trim()) && Boolean(String(form.internalData?.reviewNote || "").trim());
  return false;
}

function stageState(stageId) {
  const review = reviewFor(stageId);
  if (review) {
    return {
      label: review.statusLabel || (review.status === "approved" ? "已通过" : review.status === "rejected" ? "已驳回" : "审批中"),
      tone: review.status === "approved" ? "is-complete" : review.status === "rejected" ? "is-rejected" : "is-reviewing",
      complete: review.status === "approved",
    };
  }
  const complete = localStageComplete(stageId);
  return { label: complete ? "已填写" : "待补充", tone: complete ? "is-complete" : "is-pending", complete };
}

function setPaymentMode(mode) {
  if (!stageEditable("payment")) return;
  form.paymentPlan.mode = mode === "manual" ? "manual" : "standard";
  if (form.paymentPlan.mode === "standard") {
    form.paymentPercent = Number(form.paymentPlan.advancePercent ?? form.paymentPercent ?? 30);
  }
}

function handlePaymentModeKeydown(event) {
  if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
  event.preventDefault();
  setPaymentMode(form.paymentPlan.mode === "manual" ? "standard" : "manual");
  nextTick(() => contractPanelRef.value?.querySelector(`[data-payment-mode-tab="${form.paymentPlan.mode}"]`)?.focus({ preventScroll: true }));
}

function handleLineAttachments(index, event) {
  const files = Array.from(event.currentTarget.files || []);
  event.currentTarget.value = "";
  if (!files.length || !form.lines[index]) return;
  form.lines[index].customFilesText = [...new Set([
    ...lines(form.lines[index].customFilesText || ""),
    ...files.map((file) => file.name),
  ])].join("\n");
}

function lines(value) { return value.split("\n").map((item) => item.trim()).filter(Boolean); }
function productTypeOptions(current) {
  if (!current || productTypes.value.some((item) => item.value === current)) return productTypes.value;
  return [{ value: current, label: current === "custom" ? "定制产品（历史值）" : "标准产品（历史值）" }, ...productTypes.value];
}
function emptyContractLine(index = form.lines.length) {
  return {
    productId: "",
    productNo: "",
    productCode: "",
    productName: "",
    productType: "standard",
    specification: "",
    brand: "",
    quantity: 1,
    unit: "件",
    unitPrice: 0,
    costPrice: 0,
    taxRate: 13,
    standardLeadDays: Number(values.value.standard_lead_days?.default || 25),
    dueDate: "",
    description: "",
    remark: "",
    customRequirements: {
      makeBuy: "外购",
      customized: "no",
      shippingMethod: "",
      labelContent: "",
      customContent: "",
    },
    customFilesText: "",
    _draftKey: `contract-line-${Date.now()}-${index}-${Math.random().toString(36).slice(2, 7)}`,
  };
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

function cloneFeeValue(value, fallback = {}) {
  try {
    return JSON.parse(JSON.stringify(value));
  } catch {
    return fallback;
  }
}

function feeBudgetCalculationFor(fee, estimate = fee?.budgetDetail || {}) {
  return calculateContractFee({
    fee,
    lines: form.lines,
    estimate,
    defaults: contractFeeBudgetDefaults.value,
    productServiceDefaults: productLibraryServiceDefaults.value,
    deliveryInfo: form.deliveryInfo,
  });
}

function feeBudgetTemp(row) {
  const key = String(row?.lineId || "");
  if (!feeBudgetDraft.temp[key] || typeof feeBudgetDraft.temp[key] !== "object") feeBudgetDraft.temp[key] = {};
  return feeBudgetDraft.temp[key];
}

function feeBudgetProductName(row) {
  return String(row?.line?.productName || row?.line?.name || "产品").trim() || "产品";
}

function feeBudgetSourceText(row) {
  if (row.serviceSourceType === "temporary") return "当前订单临时值";
  if (row.serviceSourceType === "settings-product") return "来自产品服务单价设置";
  if (row.serviceSourceType === "settings") return "来自合同费用设置";
  if (row.serviceSourceType === "product") return `来自产品资料：${feeBudgetProductName(row)}`;
  return "缺少资料时按当前默认值";
}

function openContractFeeBudget(fee) {
  if (!fee || !stageEditable("fees")) return;
  feeBudgetTarget.value = fee;
  const detail = fee.budgetDetail && typeof fee.budgetDetail === "object" ? fee.budgetDetail : {};
  const mode = feeMode(fee.name);
  Object.assign(feeBudgetDraft, {
    distance: detail.distance ?? form.deliveryInfo?.distanceKm ?? form.deliveryInfo?.distance ?? "",
    kmPrice: detail.kmPrice ?? contractFeeBudgetDefaults.value.transportKmPrice,
    unitPrice: detail.unitPrice ?? (mode === "unload" ? contractFeeBudgetDefaults.value.unloadUnitPrice : contractFeeBudgetDefaults.value.stairsUnitPrice),
    travelFee: detail.travelFee ?? contractFeeBudgetDefaults.value.debugTravelFee,
    manualAmount: detail.manualAmount ?? (fee.amount === "" ? "" : fee.amount),
    temp: cloneFeeValue(detail.temp, {}),
  });
  for (const [index, line] of form.lines.entries()) feeBudgetTemp({ lineId: feeBudgetLineKey(line, index) });
}

function closeContractFeeBudget() {
  feeBudgetTarget.value = null;
  feeBudgetDraft.temp = {};
}

function saveContractFeeBudget() {
  const fee = feeBudgetTarget.value;
  if (!fee) return;
  const calculation = feeBudgetCalculationFor(fee, feeBudgetDraft);
  fee.amount = calculation.amount;
  const previous = fee.budgetDetail && typeof fee.budgetDetail === "object" ? fee.budgetDetail : {};
  fee.budgetDetail = budgetDetailFromCalculation(calculation, previous);
  delete fee.budgetDetail.autoCalculated;
  fee.note = calculation.formulaDetail;
  closeContractFeeBudget();
}

function markFeeManual(fee) {
  if (fee?.budgetDetail && typeof fee.budgetDetail === "object") fee.budgetDetail.autoCalculated = false;
}

function recalculateNewContractFees() {
  if (contract.value || !Array.isArray(form.fees)) return;
  for (const fee of form.fees) {
    if (fee?.id || fee?.budgetDetail?.autoCalculated !== true) continue;
    const detail = fee.budgetDetail && typeof fee.budgetDetail === "object" ? fee.budgetDetail : {};
    const calculation = feeBudgetCalculationFor(fee, { distance: detail.distance, temp: detail.temp, manualAmount: detail.manualAmount });
    fee.amount = calculation.amount;
    fee.budgetDetail = { ...budgetDetailFromCalculation(calculation, detail), autoCalculated: true };
  }
}
function addContractLine() {
  if (!stageEditable("products")) return;
  openProductPicker();
}
function removeContractLine(index) {
  if (!stageEditable("products")) return;
  if (form.lines.length <= 1) {
    error.value = "合同至少需要保留一个产品明细";
    return;
  }
  form.lines.splice(index, 1);
}
function catalogCode(item) { return String(item?.kingdeeCode || item?.productCode || item?.code || item?.itemCode || "").trim(); }
function catalogProductId(item) { return String(item?.id || item?.productId || item?.itemId || "").trim(); }
function catalogName(item) { return String(item?.label || item?.name || item?.productName || "").trim(); }
function catalogSpec(item) { return String(item?.product_model || item?.spec_text || item?.model || item?.specification || "").trim(); }
function catalogUnit(item) { return String(item?.quantity_unit || item?.unit || item?.quantityUnit || "件").trim() || "件"; }
function catalogA1Price(item) {
  const value = Number(item?.unitPrice ?? item?.unit_price ?? item?.factoryPrice ?? item?.factory_price ?? item?.priceInfo?.a1Approved ?? 0);
  return Number.isFinite(value) && value >= 0 ? value : 0;
}
function catalogPrice(item) {
  const raw = item?.salespersonPrice
    ?? item?.salesperson_price
    ?? item?.priceInfo?.salespersonAuto;
  if (raw === null || raw === undefined || String(raw).trim() === "") return catalogA1Price(item);
  const value = Number(raw);
  return Number.isFinite(value) && value >= 0 ? value : catalogA1Price(item);
}
function catalogCostPrice(item) {
  const value = Number(item?.costPrice ?? item?.cost_price ?? item?.priceInfo?.costPrice);
  return Number.isFinite(value) && value >= 0 ? value : catalogA1Price(item);
}
function openProductPicker(line = null) {
  if (!stageEditable("products")) return;
  productPickerTarget.value = line;
  productPickerOpen.value = true;
}
function closeProductPicker() {
  productPickerOpen.value = false;
  productPickerTarget.value = null;
}
function applyCatalogProductToLine(line, item, quantity, { preserveContractFields = false } = {}) {
  const priorQuantity = line.quantity;
  const priorDueDate = line.dueDate;
  Object.assign(line, {
    productId: catalogProductId(item),
    productCode: catalogCode(item),
    productName: catalogName(item),
    specification: catalogSpec(item),
    unit: catalogUnit(item),
    brand: String(item?.brand || item?.product_brand || "").trim(),
    quantity,
    unitPrice: catalogPrice(item),
    costPrice: catalogCostPrice(item),
    productType: String(item?.productType || item?.product_type || line.productType || "standard").trim(),
    dueDate: String(item?.dueDate || item?.deliveryDate || "").slice(0, 10),
    customRequirements: {
      ...(line.customRequirements || {}),
      productCatalogProduct: item,
      catalogSnapshot: item,
    },
  });
  if (preserveContractFields) {
    line.quantity = priorQuantity;
    line.dueDate = priorDueDate;
  }
}
function addCatalogProducts(selections) {
  if (!stageEditable("products") || !Array.isArray(selections)) return;
  if (productPickerTarget.value) {
    const selection = selections[0];
    if (selection?.item) {
      applyCatalogProductToLine(
        productPickerTarget.value,
        selection.item,
        Math.max(1, Math.floor(Number(selection.quantity) || 1)),
        { preserveContractFields: true },
      );
    }
    closeProductPicker();
    return;
  }
  for (const selection of selections) {
    const item = selection?.item;
    if (!item) continue;
    const productId = catalogProductId(item);
    const code = catalogCode(item);
    const existing = form.lines.find((line) => [
      String(line?.productId || "").trim(),
      String(line?.productCode || "").trim(),
    ].some((identity) => identity && [productId, code].includes(identity)));
    const quantity = Math.max(1, Math.floor(Number(selection?.quantity) || 1));
    if (existing) {
      existing.quantity = Math.max(0, Number(existing.quantity) || 0) + quantity;
      continue;
    }
    const line = emptyContractLine();
    line.productNo = `${props.order.orderNo}-P${String(form.lines.length + 1).padStart(2, "0")}`;
    applyCatalogProductToLine(line, item, quantity);
    form.lines.push(line);
  }
  closeProductPicker();
}
function hydrate() {
  const value = contract.value;
  selectedCrmCustomer.value = crmCustomerFromRecord(value) || crmCustomerFromRecord(props.order);
  form.contractNo = value?.contractNo || "";
  form.contractType = value?.contractType || "standard";
  form.signingUnit = value?.signingUnit || "";
  form.crmCompanyEntityId = String(value?.crmCompanyEntityId || value?.signingUnitProfile?.crmCompanyEntityId || "").trim();
  selectedCrmCompanyEntityId.value = form.crmCompanyEntityId;
  form.customerName = selectedCrmCustomer.value?.name || value?.customerName || props.order.customer;
  form.customerContact = value?.customerContact || "";
  form.customerPhone = value?.customerPhone || "";
  form.customerAddress = value?.customerAddress || "";
  form.customerBusinessInfo = customerBusinessInfoFrom(selectedCrmCustomer.value);
  Object.assign(customerBusinessInfoDraft, emptyCustomerBusinessInfo(), form.customerBusinessInfo);
  customerBusinessInfoEditing.value = false;
  customerBusinessInfoError.value = "";
  form.projectName = value?.projectName || props.order.title;
  form.proposedSignDate = value?.proposedSignDate || new Date().toISOString().slice(0, 10);
  form.deliveryDate = value?.deliveryDate || props.order.shipDate;
  form.paymentTerms = value?.paymentTerms || props.order.paymentTerms;
  form.paymentPercent = value?.paymentPercent ?? 30;
  const sourcePaymentPlan = value?.paymentPlan && typeof value.paymentPlan === "object" ? value.paymentPlan : {};
  const sourcePaymentMode = sourcePaymentPlan.mode === "manual" || sourcePaymentPlan.mode === "preset" ? "manual" : "standard";
  form.paymentPlan = {
    mode: sourcePaymentMode,
    advancePercent: Number(sourcePaymentPlan.advancePercent ?? value?.paymentPercent ?? 30),
    manualTerm: String(sourcePaymentPlan.manualTerm || sourcePaymentPlan.presetTerm || (sourcePaymentMode === "manual" ? value?.paymentTerms || "" : "")).trim(),
  };
  form.paymentPercent = form.paymentPlan.advancePercent;
  const recipientSummary = [value?.customerAddress, value?.customerContact, value?.customerPhone]
    .map((item) => String(item || "").trim())
    .filter(Boolean)
    .join(" / ");
  form.deliveryInfo = {
    date: value?.deliveryDate || props.order.shipDate || "",
    leadTimeText: value?.signingUnitProfile?.deliveryLeadTime || "预付款到账后25天左右",
    address: recipientSummary,
    consignee: value?.customerContact || "",
    phone: value?.customerPhone || "",
    packageRequirement: "按产品标准包装",
    transportRequirement: "按双方确认方式运输",
    ...(value?.deliveryInfo || {}),
  };
  form.clauses = { ...(values.value.contract_template?.clauses || {}), ...(value?.clauses || {}) };
  form.internalData = { grossProfit: "", reviewNote: "", supplierPayment: "", ...(value?.internalData || {}) };
  form.attachmentsText = (value?.attachments || []).join("\n");
  form.orderAttachmentsText = (value?.internalData?.orderAttachments || props.order.attachments || []).join("\n");
  form.lines = value?.lines?.length
    ? value.lines.map((item, index) => {
        const custom = item.customRequirements && typeof item.customRequirements === "object" ? item.customRequirements : {};
        return {
          ...emptyContractLine(index),
          ...item,
          dueDate: item.dueDate || custom.dueDate || value?.deliveryDate || "",
          customRequirements: {
            ...custom,
            makeBuy: String(custom.makeBuy || "外购"),
            customized: custom.customized === true || custom.customized === "yes" || item.productType === "custom" ? "yes" : "no",
            shippingMethod: String(custom.shippingMethod || ""),
            labelContent: String(custom.labelContent || ""),
            customContent: String(custom.customContent || item.description || ""),
          },
          customFilesText: (item.customFiles || custom.files || []).join("\n"),
          _draftKey: item.id || item.productNo || `contract-line-${index}`,
        };
      })
    : props.order.products.map((item, index) => ({
        ...emptyContractLine(index),
        productNo: item.productNo,
        productCode: item.productCode || item.productNo,
        productName: item.name,
        productType: item.productType || "standard",
        specification: item.specification || "",
        brand: item.customRequirements?.brand || item.brand || "",
        quantity: item.quantity,
        unit: item.unit || "件",
        unitPrice: Number(item.unitPrice || 0),
        costPrice: Number(item.costPrice || 0),
        taxRate: 13,
        standardLeadDays: values.value.standard_lead_days?.byProduct?.[item.productNo] || values.value.standard_lead_days?.default || 25,
        dueDate: value?.deliveryDate || props.order.shipDate || "",
        description: item.requirement || "",
        remark: item.remark || "",
        customRequirements: {
          ...(item.customRequirements || {}),
          makeBuy: String(item.customRequirements?.makeBuy || "外购"),
          customized: item.customRequirements?.customized === true || item.productType === "custom" ? "yes" : "no",
          shippingMethod: String(item.customRequirements?.shippingMethod || ""),
          labelContent: String(item.customRequirements?.labelContent || ""),
          customContent: String(item.customRequirements?.customContent || item.requirement || ""),
        },
        customFilesText: (item.attachments || item.customRequirements?.files || []).join("\n"),
        _draftKey: item.productNo || `contract-line-${index}`,
      }));
  const savedFees = new Map((value?.fees || []).map((fee) => [String(fee.name || "").trim(), fee]));
  form.fees = CONTRACT_FEE_NAMES.map((name) => {
    const item = savedFees.get(name) || {};
    const description = String(item.note || item.budgetDetail?.formulaDetail || "");
    return {
      ...item,
      name,
      owner: item.owner || "客户承担",
      amount: item.amount ?? 0,
      budgetDetail: { ...(item.budgetDetail || {}), formulaDetail: description, ...(!item.id ? { autoCalculated: true } : {}) },
      note: description,
      _draftKey: item.id || name,
    };
  });
  if (form.contractType === "standard" && crmCompanyEntitiesLoaded.value) {
    const entity = findCrmCompanyEntity(form.crmCompanyEntityId || form.signingUnit)
      || (!value ? crmCompanyEntities.value[0] : null);
    if (entity) {
      selectedCrmCompanyEntityId.value = entity.id;
      form.crmCompanyEntityId = entity.id;
      form.signingUnit = entity.companyName;
    }
  }
  recalculateNewContractFees();
  if (selectedCrmCustomer.value) void loadCrmCustomerDetail(selectedCrmCustomer.value);
  nextTick(captureFormBaseline);
}
watch(() => props.order, hydrate, { immediate: true, deep: true });
watch(() => form.lines, () => {
  if (!contract.value) recalculateNewContractFees();
}, { deep: true });

function handleCrmCustomerSelect(value) {
  const next = normalizeCrmCustomer(value);
  const currentId = crmCustomerId(props.order);
  if (next && currentId && crmCustomerId(next) !== currentId) {
    error.value = "订单已绑定 CRM 客户，合同客户不能切换";
    selectedCrmCustomer.value = crmCustomerFromRecord(props.order);
    form.customerName = selectedCrmCustomer.value?.name || props.order.customer || "";
    return;
  }
  selectedCrmCustomer.value = next;
  form.customerName = next?.name || (currentId ? props.order.customer || "" : "");
  if (next) void loadCrmCustomerDetail(next);
}

function contractPayload() {
  recalculateNewContractFees();
  const crmCustomerSnapshot = buildCrmCustomerSnapshot({
    ...(selectedCrmCustomer.value || crmCustomerFromRecord(props.order) || {}),
    ...(form.customerBusinessInfo || {}),
  });
  const crmId = crmCustomerId(crmCustomerSnapshot);
  if (props.order.orderType !== "internal" && !crmId) {
    throw new Error("合同必须绑定CRM客户");
  }
  const orderCrmId = crmCustomerId(props.order);
  if (orderCrmId && crmId && orderCrmId !== crmId) {
    throw new Error("订单已绑定CRM客户，合同客户不能切换");
  }
  const paymentPlan = form.paymentPlan.mode === "manual"
    ? { mode: "manual", manualTerm: String(form.paymentPlan.manualTerm || "").trim() }
    : { mode: "standard", advancePercent: Number(form.paymentPlan.advancePercent ?? form.paymentPercent ?? 30) };
  const paymentTerms = paymentPlan.mode === "manual"
    ? paymentPlan.manualTerm
    : `预付款${paymentPlan.advancePercent}%，发货前付清`;
  const deliveryInfo = {
    ...(form.deliveryInfo && typeof form.deliveryInfo === "object" ? form.deliveryInfo : {}),
    date: String(form.deliveryDate || form.deliveryInfo?.date || "").trim(),
    address: String(form.deliveryInfo?.address || form.customerAddress || "").trim(),
    consignee: String(form.deliveryInfo?.consignee || form.customerContact || "").trim(),
    phone: String(form.deliveryInfo?.phone || form.customerPhone || "").trim(),
    standardLeadDays: contractStandardLeadDays.value,
  };
  const grossProfit = Number(contractGrossProfit.value.toFixed(2));
  const grossMargin = Number(contractGrossMargin.value.toFixed(2));
  const payload = {
    contractNo: String(form.contractNo || "").trim(),
    contractType: form.contractType === "nonstandard" ? "nonstandard" : "standard",
    signingUnit: form.contractType === "standard" ? String(form.signingUnit || "").trim() : "",
    signingUnitProfile: form.contractType === "standard" ? signingUnitProfile(form.signingUnit) : {},
    ...(form.contractType === "standard" && selectedCrmCompanyEntityId.value
      ? { crmCompanyEntityId: selectedCrmCompanyEntityId.value }
      : {}),
    customerName: String(form.customerName || "").trim(),
    projectName: String(form.projectName || "").trim(),
    proposedSignDate: String(form.proposedSignDate || "").trim(),
    deliveryDate: String(form.deliveryDate || deliveryInfo.date || "").trim(),
    paymentPlan,
    paymentTerms,
    paymentPercent: Number(paymentPlan.advancePercent ?? form.paymentPercent ?? 30),
    customerAddress: deliveryInfo.address || form.customerAddress,
    customerContact: deliveryInfo.consignee || form.customerContact,
    customerPhone: deliveryInfo.phone || form.customerPhone,
    deliveryInfo,
    clauses: { ...(form.clauses || {}) },
    attachments: lines(form.attachmentsText),
    internalData: {
      ...(form.internalData || {}),
      grossProfit: String(grossProfit),
      grossMargin: String(grossMargin),
      orderAttachments: lines(form.orderAttachmentsText),
    },
    lines: form.lines.map((item) => {
      const customFiles = lines(item.customFilesText || item.customRequirements?.files?.join("\n") || "");
      const custom = item.customRequirements && typeof item.customRequirements === "object" ? item.customRequirements : {};
      return {
        productNo: String(item.productNo || "").trim(),
        productCode: String(item.productCode || "").trim(),
        productName: String(item.productName || "").trim(),
        productType: String(item.productType || "standard"),
        specification: String(item.specification || "").trim(),
        brand: String(item.brand || "").trim(),
        quantity: Number(item.quantity || 0),
        unit: String(item.unit || "").trim(),
        unitPrice: Number(item.unitPrice || 0),
        costPrice: Number(item.costPrice || 0),
        taxRate: Number(item.taxRate ?? 13),
        standardLeadDays: Number(item.standardLeadDays || 0),
        dueDate: String(item.dueDate || "").trim(),
        description: String(item.description || custom.customContent || "").trim(),
        remark: String(item.remark || "").trim(),
        customFiles,
        attachments: customFiles,
        customRequirements: {
          ...custom,
          makeBuy: String(custom.makeBuy || "").trim(),
          customized: custom.customized === true || custom.customized === "yes" || item.productType === "custom",
          shippingMethod: String(custom.shippingMethod || "").trim(),
          labelContent: String(custom.labelContent || "").trim(),
          customContent: String(custom.customContent || item.description || "").trim(),
          dueDate: String(item.dueDate || "").trim(),
          files: customFiles,
        },
      };
    }),
    fees: form.fees.map((fee) => {
      const budgetDetail = fee?.budgetDetail && typeof fee.budgetDetail === "object" ? { ...fee.budgetDetail } : {};
      delete budgetDetail.autoCalculated;
      return {
        name: String(fee?.name || "").trim(),
        owner: String(fee?.owner || "").trim(),
        amount: fee?.amount === "" || fee?.amount === null || fee?.amount === undefined ? "" : Number(fee.amount),
        budgetDetail,
        note: contractFeeDescription(fee).trim(),
      };
    }),
  };
  if (crmId) {
    payload.crmCustomerId = crmId;
    payload.crmCustomerSnapshot = crmCustomerSnapshot;
    payload.internalData = {
      ...(payload.internalData || {}),
      crmCustomerId: crmId,
      crmCustomerSnapshot,
    };
    payload.customerName = crmCustomerSnapshot.name || form.customerName;
  }
  return payload;
}
function reviewFor(stageId) { return stageReviews.value.find((item) => item.stageId === stageId) || null; }
function stageEditable(stageId) {
  if (!editable.value) return false;
  const review = reviewFor(stageId);
  if (!review || review.status !== "approved") return true;
  return contract.value?.internalData?._editableStage === stageId;
}
async function run(action) {
  if (operationBusy.value) return false;
  localBusy.value = true;
  error.value = "";
  try {
    await props.mutate(action);
    return true;
  }
  catch (reason) { error.value = reason instanceof Error ? reason.message : "合同操作失败"; throw reason; }
  finally { localBusy.value = false; }
}
async function save() {
  if (operationBusy.value) return;
  if (!validateContractForm()) return;
  contractAction.value = "save";
  try {
    const completed = await run(() => productionOrderApi.saveContract(props.order.orderNo, contractPayload()));
    if (!completed) return;
    await nextTick();
    captureFormBaseline();
  } catch {
    // The action error remains visible in this contract panel.
    validationIssue.value = { key: "", stageId: "", selector: "" };
    revealContractTarget();
  } finally {
    contractAction.value = "";
  }
}
async function submit() {
  if (operationBusy.value) return;
  if (!validateContractForm()) return;
  contractAction.value = "submit";
  try {
    const completed = await run(async () => {
      await productionOrderApi.saveContract(props.order.orderNo, contractPayload());
      return productionOrderApi.submitContract(props.order.orderNo, { category: form.contractType === "nonstandard" ? "非标合同审批" : "合同审核" });
    });
    if (!completed) return;
    await nextTick();
    captureFormBaseline();
  } catch {
    // The action error remains visible in this contract panel.
    validationIssue.value = { key: "", stageId: "", selector: "" };
    revealContractTarget();
  } finally {
    contractAction.value = "";
  }
}
async function openRiskCheck() {
  riskCheckOpen.value = true;
  riskCheckLoading.value = true;
  riskCheckError.value = "";
  try {
    const response = await productionOrderApi.contractRiskCheck(props.order.orderNo);
    riskCheck.value = response?.item || null;
  } catch (reason) {
    riskCheck.value = null;
    riskCheckError.value = reason instanceof Error ? reason.message : "风险项校验失败";
  } finally {
    riskCheckLoading.value = false;
  }
}
function closeRiskCheck() {
  if (riskCheckLoading.value) return;
  riskCheckOpen.value = false;
  riskCheckError.value = "";
}
function requestWriteDialogClose(dialog) {
  if (operationBusy.value) return;
  error.value = "";
  if (dialog === "preorder") preorderOpen.value = false;
  else if (dialog === "sign") signOpen.value = false;
  else if (dialog === "void") {
    preorderVoidOpen.value = false;
    contractVoidOpen.value = false;
  } else if (dialog === "decision") decisionTarget.value = null;
  else if (dialog === "level") addLevelTarget.value = null;
  else if (dialog === "return") returnTarget.value = null;
  else if (dialog === "cancel-submit") cancelSubmitOpen.value = false;
}
function openPreorderDialog() {
  if (operationBusy.value) return;
  error.value = "";
  preorderOpen.value = true;
}
function openSignDialog() {
  if (operationBusy.value) return;
  error.value = "";
  signOpen.value = true;
}
function openVoidDialog(kind) {
  if (operationBusy.value) return;
  error.value = "";
  voidForm.reason = "";
  preorderVoidOpen.value = kind === "preorder";
  contractVoidOpen.value = kind === "contract";
}
function openCancelSubmitDialog() {
  if (operationBusy.value) return;
  error.value = "";
  cancelSubmitOpen.value = true;
}
async function cancelSubmit() {
  if (operationBusy.value) return;
  try {
    await run(() => productionOrderApi.cancelContractSubmit(props.order.orderNo));
    cancelSubmitOpen.value = false;
    closeRiskCheck();
  } catch {
    // The action error is rendered in the panel.
  }
}
async function submitPreorder() {
  if (operationBusy.value) return;
  try { await run(() => productionOrderApi.submitPreorder(props.order.orderNo, { reason: preorderForm.reason, conclusion: preorderForm.conclusion, proofFiles: lines(preorderForm.proofFilesText) })); preorderOpen.value = false; }
  catch { /* error is rendered in the panel */ }
}
async function submitPreorderVoid() {
  if (operationBusy.value) return;
  try { await run(() => productionOrderApi.voidPreorder(props.order.orderNo, { reason: voidForm.reason })); preorderVoidOpen.value = false; }
  catch { /* error is rendered in the panel */ }
}
async function submitContractVoid() {
  if (operationBusy.value) return;
  try { await run(() => productionOrderApi.voidContract(props.order.orderNo, { reason: voidForm.reason })); contractVoidOpen.value = false; }
  catch { /* error is rendered in the panel */ }
}
onMounted(() => {
  // The immediate order watcher has already hydrated the form. Keep auxiliary
  // lookups independent so a slow response cannot reset fields the user has
  // started editing, and a transient settings failure does not reject Vue's
  // mounted hook or prevent the remaining directories from loading.
  void loadBusinessSettings().catch(() => {});
  void loadCrmCompanyEntities();
  void productionOrderApi.approvalDirectory()
    .then((response) => { approvalEmployees.value = response.items || []; })
    .catch(() => { approvalEmployees.value = []; });
});
async function sign() {
  if (operationBusy.value) return;
  try { await run(() => productionOrderApi.signContract(props.order.orderNo, { signDate: signForm.signDate, signedFiles: lines(signForm.signedFilesText) })); signOpen.value = false; }
  catch { /* error is rendered in the panel */ }
}
function openDecision(task, decision) {
  if (operationBusy.value) return;
  error.value = "";
  decisionTarget.value = task;
  decisionForm.decision = decision;
  decisionForm.note = decision === "approve" ? "审批同意" : "";
}
async function decide() {
  if (operationBusy.value || !decisionTarget.value) return;
  try { await run(() => productionOrderApi.decideApproval(decisionTarget.value.id, decisionForm)); decisionTarget.value = null; }
  catch { /* error is rendered in the panel */ }
}
function openAddLevel(review) {
  if (operationBusy.value) return;
  error.value = "";
  addLevelTarget.value = review;
  levelForm.name = "追加领导审批";
  levelForm.approverDescription = "上一级领导";
  levelForm.approvalMode = "追加审批";
  levelForm.assigneeId = "";
}
async function addLevel() {
  if (operationBusy.value) return;
  const employee = approvalEmployees.value.find((item) => String(item.id) === String(levelForm.assigneeId));
  if (!addLevelTarget.value || !employee) {
    error.value = "请选择有效的组织架构审批人";
    return;
  }
  try { await run(() => productionOrderApi.addApprovalLevel(addLevelTarget.value.id, { levelCode: `extra-${Date.now()}`, name: levelForm.name, approverDescription: levelForm.approverDescription, approvalMode: levelForm.approvalMode, assignees: [{ id: employee.id, name: employee.name }] })); addLevelTarget.value = null; }
  catch { /* error is rendered in the panel */ }
}
function openReturn(review) {
  if (operationBusy.value) return;
  error.value = "";
  returnTarget.value = review;
  returnForm.reason = "";
}
async function returnStage() {
  if (operationBusy.value || !returnTarget.value) return;
  try { await run(() => productionOrderApi.returnContractStage(props.order.orderNo, returnTarget.value.stageId, { reason: returnForm.reason })); returnTarget.value = null; }
  catch { /* error is rendered in the panel */ }
}

const previewContract = computed(() => ({
  ...(contract.value || {}),
  contractNo: form.contractNo || contract.value?.contractNo || "",
  contractType: form.contractType,
  signingUnit: form.signingUnit,
  signingUnitProfile: editable.value
    ? signingUnitProfile(form.signingUnit)
    : (contract.value?.signingUnitProfile || signingUnitProfile(form.signingUnit)),
  customerName: form.customerName,
  customerContact: form.customerContact,
  customerPhone: form.customerPhone,
  customerAddress: form.customerAddress,
  projectName: form.projectName,
  proposedSignDate: form.proposedSignDate,
  deliveryDate: form.deliveryDate,
  paymentTerms: form.paymentPlan?.mode === "manual"
    ? String(form.paymentPlan.manualTerm || "").trim()
    : `预付款${Number(form.paymentPlan?.advancePercent ?? form.paymentPercent ?? 30)}%，发货前付清`,
  paymentPercent: Number(form.paymentPlan?.advancePercent ?? form.paymentPercent ?? 30),
  paymentPlan: form.paymentPlan?.mode === "manual"
    ? { mode: "manual", manualTerm: String(form.paymentPlan.manualTerm || "").trim() }
    : { mode: "standard", advancePercent: Number(form.paymentPlan?.advancePercent ?? form.paymentPercent ?? 30) },
  deliveryInfo: form.deliveryInfo,
  clauses: form.clauses,
  internalData: {
    ...(form.internalData || {}),
    grossProfit: String(Number(contractGrossProfit.value.toFixed(2))),
    grossMargin: String(Number(contractGrossMargin.value.toFixed(2))),
  },
  attachments: lines(form.attachmentsText),
  lines: form.lines,
  fees: form.fees,
}));
function openContractPreview() { previewOpen.value = true; }
function exportContract() { exportOpen.value = true; }
function confirmContractExport(format) {
  exportOpen.value = false;
  previewRef.value?.download?.(format);
}
</script>

<template>
  <div ref="contractPanelRef" class="contract-panel contract-workflow" data-ai-component="contract-workflow" aria-label="合同审批阶段">
    <p v-if="error" ref="errorRef" class="inline-alert is-error" role="alert" tabindex="-1">{{ error }}</p>
    <div class="section-title-row"><div><h3>合同与预订单</h3><p>预订单审批可先行接单，后补签合同不会回退生产节点。</p></div><div class="row-actions"><StatusBadge :status="order.preorderStatus" :label="order.preorderStatusLabel" /><StatusBadge v-if="contract" :status="contract.status" :label="contract.statusLabel" /></div></div>
    <div v-if="!readOnly && canEditContract && order.orderType !== 'internal' && !order.acceptedAt && !['approved', 'pending'].includes(order.preorderStatus)" class="action-bar"><button class="secondary-button" type="button" :disabled="operationBusy" @click="openPreorderDialog"><ShieldCheck /> 申请预订单先行执行</button></div>
    <section id="contract-stage-type" class="contract-stage-card" :class="{ complete: stageState('type').complete }" data-ai-stage="type">
      <button class="contract-stage-header" type="button" aria-controls="contract-stage-type-body" :aria-expanded="stageOpen.type" @click="toggleStage('type')"><span class="contract-stage-number" aria-hidden="true">1</span><span class="contract-stage-header-copy"><strong>合同类型和签约单位</strong></span><span class="contract-stage-state" :class="stageState('type').tone">{{ stageState('type').label }}</span><ChevronDown :class="{ rotated: stageOpen.type }" aria-hidden="true" /></button>
      <div id="contract-stage-type-body" v-show="stageOpen.type" class="contract-stage-body">
        <div class="form-grid columns-2 contract-type-grid">
          <label><span>合同类型</span><OrderFormSelect v-model="form.contractType" :options="contractTypeOptions" :clearable="false" :searchable="false" :disabled="!stageEditable('type')" aria-label="合同类型" /></label>
          <label><span>签约单位</span><OrderFormSelect v-model="signingUnitSelectValue" :options="signingUnitOptions" :clearable="false" :disabled="!stageEditable('type') || form.contractType === 'nonstandard'" :loading="crmCompanyEntitiesLoading" :invalid="validationIssue.key === 'signingUnit' || Boolean(crmCompanyEntitiesLoadError)" data-ai-field="contract-signing-unit" aria-label="签约单位" placeholder="请选择 CRM 我司主体" /></label>
        </div>
        <p v-if="crmCompanyEntitiesLoadError" class="inline-alert is-error" role="alert">{{ crmCompanyEntitiesLoadError }} <button class="text-button" type="button" :disabled="crmCompanyEntitiesLoading" @click="loadCrmCompanyEntities({ force: true })">重试</button></p>
      </div>
    </section>

    <section id="contract-stage-basic" class="contract-stage-card" :class="{ complete: stageState('basic').complete }" data-ai-stage="basic">
      <button class="contract-stage-header" type="button" aria-controls="contract-stage-basic-body" :aria-expanded="stageOpen.basic" @click="toggleStage('basic')"><span class="contract-stage-number" aria-hidden="true">2</span><span class="contract-stage-header-copy"><strong>合同基础信息</strong></span><span class="contract-stage-state" :class="stageState('basic').tone">{{ stageState('basic').label }}</span><ChevronDown :class="{ rotated: stageOpen.basic }" aria-hidden="true" /></button>
      <div id="contract-stage-basic-body" v-show="stageOpen.basic" class="contract-stage-body">
        <div class="form-grid columns-3 order-meta-grid">
          <label><span>签订日期</span><input v-model="form.proposedSignDate" type="date" aria-label="签订日期" data-ai-field="contract-sign-date" :aria-invalid="validationIssue.key === 'signDate' || undefined" :disabled="!stageEditable('basic')" /></label>
          <CrmCustomerPicker v-if="order.orderType !== 'internal'" v-model="selectedCrmCustomer" label="客户名称" required :disabled="!stageEditable('basic') || Boolean(order.crmCustomerId)" @select="handleCrmCustomerSelect" />
          <label v-else><span>客户名称</span><input :value="form.customerName || order.customer" aria-label="客户名称" readonly /></label>
          <label><span>项目名称</span><input v-model.trim="form.projectName" aria-label="项目名称" data-ai-field="contract-project-name" :aria-invalid="validationIssue.key === 'projectName' || undefined" :disabled="!stageEditable('basic')" /></label>
        </div>
        <section class="customer-business-section" data-ai-component="crm-customer-business-info" :aria-busy="crmCustomerDetailLoading || customerBusinessInfoSaving">
          <div class="customer-business-header"><h3>客户工商信息</h3><div class="customer-business-actions"><span v-if="crmCustomerDetailLoading" class="customer-business-status" role="status"><Loader2 class="spinning" />读取中</span><button v-else-if="selectedCrmCustomer?.canEdit === true && !customerBusinessInfoEditing && stageEditable('basic')" type="button" aria-label="编辑客户工商信息" data-ai-action="crm-customer.business-info.edit" @click="beginCustomerBusinessInfoEdit"><Pencil />编辑</button><template v-else-if="customerBusinessInfoEditing"><button type="button" aria-label="取消编辑客户工商信息" :disabled="customerBusinessInfoSaving" @click="cancelCustomerBusinessInfoEdit">取消</button><button class="customer-business-save" type="button" aria-label="保存客户工商信息" :disabled="customerBusinessInfoSaving" @click="saveCustomerBusinessInfo"><Loader2 v-if="customerBusinessInfoSaving" class="spinning" /><Check v-else />{{ customerBusinessInfoSaving ? '保存中' : '保存' }}</button></template><span v-else-if="selectedCrmCustomer" class="customer-business-status">只读</span></div></div>
          <div class="customer-business-grid"><label v-for="field in customerBusinessFields" :key="field.key"><span>{{ field.label }}</span><textarea v-if="field.multiline" :value="customerBusinessInfoValue(field.key)" :readonly="!customerBusinessInfoEditing" :disabled="!selectedCrmCustomer || crmCustomerDetailLoading || customerBusinessInfoSaving" :aria-label="field.label" :data-ai-field="field.ai" rows="1" @input="updateCustomerBusinessInfoDraft(field.key, $event.target.value)" /><input v-else :value="customerBusinessInfoValue(field.key)" :readonly="!customerBusinessInfoEditing" :disabled="!selectedCrmCustomer || crmCustomerDetailLoading || customerBusinessInfoSaving" :aria-label="field.label" :data-ai-field="field.ai" :inputmode="field.key === 'businessPhone' ? 'tel' : undefined" @input="updateCustomerBusinessInfoDraft(field.key, $event.target.value)" /></label></div>
          <p v-if="customerBusinessInfoError" class="customer-business-error" role="alert">{{ customerBusinessInfoError }}</p>
        </section>
      </div>
    </section>

    <section id="contract-stage-products" class="contract-stage-card" :class="{ complete: stageState('products').complete }" data-ai-stage="products">
      <button class="contract-stage-header" type="button" aria-controls="contract-stage-products-body" :aria-expanded="stageOpen.products" @click="toggleStage('products')"><span class="contract-stage-number" aria-hidden="true">3</span><span class="contract-stage-header-copy"><strong>产品明细</strong></span><span class="contract-stage-state" :class="stageState('products').tone">{{ stageState('products').label }}</span><ChevronDown :class="{ rotated: stageOpen.products }" aria-hidden="true" /></button>
      <div id="contract-stage-products-body" v-show="stageOpen.products" class="contract-stage-body">
        <div class="section-title-row"><div class="crm-product-section-title"><h3>产品明细</h3><span class="crm-product-count">{{ form.lines.length }} 项</span></div><button v-if="stageEditable('products')" class="secondary-button" type="button" data-ai-action="contract.product.add" @click="addContractLine"><Plus /> 新增产品</button></div>
        <div class="order-product-subform-viewport external-product-subform-viewport">
          <div class="order-product-subform external-product-subform" role="table" aria-label="产品明细子表单">
            <div class="order-product-subform-head" role="row"><span role="columnheader">金蝶代码</span><span role="columnheader">自制外购</span><span role="columnheader">产品名称</span><span role="columnheader">规格型号</span><span role="columnheader">单位</span><span role="columnheader">数量</span><span role="columnheader">纳期</span><span role="columnheader">定制</span><span role="columnheader">发货方式</span><span role="columnheader">标签内容</span><span role="columnheader">品牌型号</span><span role="columnheader">定制内容</span><span role="columnheader">销售单价</span><span role="columnheader">成本价</span><span role="columnheader">税率</span><span role="columnheader">合同产品类型</span><span role="columnheader">产品需求说明</span><span role="columnheader">定制附件</span><span role="columnheader">备注</span><span role="columnheader">操作</span></div>
            <div v-for="(line, index) in form.lines" :key="line._draftKey || line.productNo || index" class="order-product-subform-row" role="row" :data-ai-row="`contract-product-${index + 1}`">
              <label class="order-product-cell" role="cell"><span class="order-product-cell-label">金蝶代码</span><input :value="line.productCode" :aria-label="`第 ${index + 1} 行金蝶代码`" readonly /></label>
              <div class="order-product-cell product-dropdown-cell" role="cell"><span class="order-product-cell-label">自制外购</span><OrderFormSelect v-model="line.customRequirements.makeBuy" :options="makeBuyOptions" :clearable="false" :searchable="false" :disabled="!stageEditable('products')" :aria-label="`第 ${index + 1} 行自制外购`" /></div>
              <label class="order-product-cell" role="cell"><span class="order-product-cell-label">产品名称</span><input v-model.trim="line.productName" :aria-label="`第 ${index + 1} 行产品名称`" data-ai-field="contract-product-name" :aria-invalid="validationIssue.key === `productName-${index}` || undefined" :disabled="!stageEditable('products')" /></label>
              <label class="order-product-cell" role="cell"><span class="order-product-cell-label">规格型号</span><input v-model.trim="line.specification" :aria-label="`第 ${index + 1} 行规格型号`" :disabled="!stageEditable('products')" /></label>
              <label class="order-product-cell" role="cell"><span class="order-product-cell-label">单位</span><input v-model.trim="line.unit" :aria-label="`第 ${index + 1} 行单位`" data-ai-field="contract-product-unit" :aria-invalid="validationIssue.key === `unit-${index}` || undefined" :disabled="!stageEditable('products')" /></label>
              <label class="order-product-cell" role="cell"><span class="order-product-cell-label">数量</span><input v-model.number="line.quantity" type="number" min="0.001" step="0.001" :aria-label="`第 ${index + 1} 行数量`" data-ai-field="contract-product-quantity" :aria-invalid="validationIssue.key === `quantity-${index}` || undefined" :disabled="!stageEditable('products')" /></label>
              <label class="order-product-cell" role="cell"><span class="order-product-cell-label">纳期</span><input v-model="line.dueDate" type="date" :aria-label="`第 ${index + 1} 行纳期`" :disabled="!stageEditable('products')" /></label>
              <div class="order-product-cell product-dropdown-cell" role="cell"><span class="order-product-cell-label">定制</span><OrderFormSelect v-model="line.customRequirements.customized" :options="customizedOptions" :clearable="false" :searchable="false" :disabled="!stageEditable('products')" :aria-label="`第 ${index + 1} 行是否定制`" /></div>
              <label class="order-product-cell" role="cell"><span class="order-product-cell-label">发货方式</span><input v-model.trim="line.customRequirements.shippingMethod" :aria-label="`第 ${index + 1} 行发货方式`" :disabled="!stageEditable('products')" /></label>
              <label class="order-product-cell" role="cell"><span class="order-product-cell-label">标签内容</span><input v-model.trim="line.customRequirements.labelContent" :aria-label="`第 ${index + 1} 行标签内容`" :disabled="!stageEditable('products')" /></label>
              <label class="order-product-cell" role="cell"><span class="order-product-cell-label">品牌型号</span><input v-model.trim="line.brand" :list="`contract-brands-${line._draftKey || index}`" :aria-label="`第 ${index + 1} 行品牌型号`" :disabled="!stageEditable('products')" /><datalist :id="`contract-brands-${line._draftKey || index}`"><option v-for="brand in brands" :key="brand">{{ brand }}</option></datalist></label>
              <label class="order-product-cell" role="cell"><span class="order-product-cell-label">定制内容</span><input v-model.trim="line.customRequirements.customContent" :aria-label="`第 ${index + 1} 行定制内容`" :disabled="!stageEditable('products')" /></label>
              <label class="order-product-cell" role="cell"><span class="order-product-cell-label">销售单价</span><input v-model.number="line.unitPrice" type="number" min="0" step="0.01" :aria-label="`第 ${index + 1} 行销售单价`" :disabled="!stageEditable('products')" /></label>
              <label class="order-product-cell" role="cell"><span class="order-product-cell-label">成本价</span><input v-model.number="line.costPrice" type="number" min="0" step="0.01" :aria-label="`第 ${index + 1} 行成本价`" :disabled="!stageEditable('products')" /></label>
              <div class="order-product-cell product-tax-cell" role="cell"><span class="order-product-cell-label">税率</span><div class="product-tax-input"><input v-model.number="line.taxRate" type="number" min="0" max="100" step="0.01" :aria-label="`第 ${index + 1} 行税率`" :disabled="!stageEditable('products')" /><span>%</span></div></div>
              <div class="order-product-cell product-type-cell" role="cell"><span class="order-product-cell-label">合同产品类型</span><OrderFormSelect v-model="line.productType" :options="productTypeOptions(line.productType)" :clearable="false" :searchable="false" :disabled="!stageEditable('products')" :aria-label="`第 ${index + 1} 行合同产品类型`" /></div>
              <label class="order-product-cell" role="cell"><span class="order-product-cell-label">产品需求说明</span><input v-model.trim="line.description" :aria-label="`第 ${index + 1} 行产品需求说明`" :disabled="!stageEditable('products')" /></label>
              <div class="order-product-cell product-attachment-cell" role="cell"><span class="order-product-cell-label">定制附件</span><label class="product-attachment-control"><input type="file" multiple :aria-label="`第 ${index + 1} 行定制附件`" :disabled="!stageEditable('products')" @change="handleLineAttachments(index, $event)" /><span class="product-attachment-button"><Paperclip />选择文件</span><span class="product-attachment-name">{{ lines(line.customFilesText).length ? `已选 ${lines(line.customFilesText).length} 个` : '未选择' }}</span></label></div>
              <label class="order-product-cell" role="cell"><span class="order-product-cell-label">备注</span><input v-model.trim="line.remark" :aria-label="`第 ${index + 1} 行备注`" :disabled="!stageEditable('products')" /></label>
              <div class="order-product-cell order-product-action-cell" role="cell"><span class="order-product-cell-label">操作</span><div class="row-actions"><button class="icon-button" type="button" title="重新选择产品" aria-label="重新选择产品" :disabled="!stageEditable('products')" @click="openProductPicker(line)"><PackageSearch /></button><button class="icon-button danger" type="button" title="删除产品" aria-label="删除产品" :disabled="!stageEditable('products') || form.lines.length <= 1" @click="removeContractLine(index)"><Trash2 /></button></div></div>
            </div>
            <p v-if="!form.lines.length" class="empty-copy order-product-empty">暂无产品，请点击“新增产品”。</p>
          </div>
        </div>
        <div class="contract-total-summary"><span>产品金额 <strong>{{ formatMoney(productTotals.amount) }}</strong></span><span>产品成本 <strong>{{ formatMoney(productTotals.cost) }}</strong></span><span>我方承担费用 <strong>{{ formatMoney(supplierFeeTotal) }}</strong></span><span>预计毛利 <strong :class="{ 'is-negative': contractGrossProfit < 0 }">{{ formatMoney(contractGrossProfit) }}</strong></span><span>毛利率 <strong>{{ contractGrossMargin.toFixed(2) }}%</strong></span></div>
      </div>
    </section>

    <section id="contract-stage-fees" class="contract-stage-card" :class="{ complete: stageState('fees').complete }" data-ai-stage="fees">
      <button class="contract-stage-header" type="button" aria-controls="contract-stage-fees-body" :aria-expanded="stageOpen.fees" @click="toggleStage('fees')"><span class="contract-stage-number" aria-hidden="true">4</span><span class="contract-stage-header-copy"><strong>订单辅助费用</strong></span><span class="contract-stage-state" :class="stageState('fees').tone">{{ stageState('fees').label }}</span><ChevronDown :class="{ rotated: stageOpen.fees }" aria-hidden="true" /></button>
      <div id="contract-stage-fees-body" v-show="stageOpen.fees" class="contract-stage-body">
        <div class="contract-fee-table" role="table" aria-label="订单辅助费用"><div class="contract-fee-row contract-fee-row-head" role="row"><span role="columnheader">费用项目</span><span role="columnheader">承担方</span><span role="columnheader">预算金额</span><span role="columnheader">计算说明和备注</span></div><div v-for="(fee, index) in form.fees" :key="fee._draftKey || fee.name" class="contract-fee-row" role="row"><span class="contract-fee-name" role="cell">{{ fee.name }}</span><label role="cell"><span class="sr-only">承担方</span><OrderFormSelect v-model="fee.owner" :options="feeOwners" :clearable="false" :searchable="false" :disabled="!stageEditable('fees')" :aria-label="`第 ${index + 1} 行费用承担方`" /></label><div class="contract-fee-budget-cell" role="cell"><input v-model.number="fee.amount" type="number" min="0" step="0.01" :aria-label="`第 ${index + 1} 行费用预算金额`" :disabled="!stageEditable('fees')" @input="markFeeManual(fee)" /><button class="icon-button" type="button" title="按距离、体积或产品服务单价计算" :aria-label="`计算${fee.name}预算`" :disabled="!stageEditable('fees')" @click="openContractFeeBudget(fee)"><Calculator /></button></div><label role="cell"><span class="sr-only">计算说明和备注</span><input :value="contractFeeDescription(fee)" :aria-label="`第 ${index + 1} 行费用计算说明和备注`" :disabled="!stageEditable('fees')" @input="updateContractFeeDescription(fee, $event.target.value)" /></label></div></div>
      </div>
    </section>

    <section id="contract-stage-payment" class="contract-stage-card" :class="{ complete: stageState('payment').complete }" data-ai-stage="payment">
      <button class="contract-stage-header" type="button" aria-controls="contract-stage-payment-body" :aria-expanded="stageOpen.payment" @click="toggleStage('payment')"><span class="contract-stage-number" aria-hidden="true">5</span><span class="contract-stage-header-copy"><strong>付款方式</strong></span><span class="contract-stage-state" :class="stageState('payment').tone">{{ stageState('payment').label }}</span><ChevronDown :class="{ rotated: stageOpen.payment }" aria-hidden="true" /></button>
      <div id="contract-stage-payment-body" v-show="stageOpen.payment" class="contract-stage-body"><div class="segmented-control contract-payment-mode" role="tablist" aria-label="付款方案类型"><button type="button" role="tab" data-payment-mode-tab="standard" :aria-selected="form.paymentPlan.mode === 'standard'" :tabindex="form.paymentPlan.mode === 'standard' ? 0 : -1" :class="{ active: form.paymentPlan.mode === 'standard' }" :disabled="!stageEditable('payment')" @click="setPaymentMode('standard')" @keydown="handlePaymentModeKeydown">标准比例</button><button type="button" role="tab" data-payment-mode-tab="manual" :aria-selected="form.paymentPlan.mode === 'manual'" :tabindex="form.paymentPlan.mode === 'manual' ? 0 : -1" :class="{ active: form.paymentPlan.mode === 'manual' }" :disabled="!stageEditable('payment')" @click="setPaymentMode('manual')" @keydown="handlePaymentModeKeydown">手工约定</button></div><div v-if="form.paymentPlan.mode === 'standard'" class="form-grid columns-3 payment-detail-grid"><label><span>预付款比例</span><div class="suffix-input"><input v-model.number="form.paymentPlan.advancePercent" type="number" min="0" max="100" step="1" :disabled="!stageEditable('payment')" @input="form.paymentPercent = form.paymentPlan.advancePercent" /><span>%</span></div></label><div class="payment-amount-read"><span>预付款金额</span><strong>{{ formatMoney(productTotals.amount * Number(form.paymentPlan.advancePercent || 0) / 100) }}</strong></div><div class="payment-amount-read"><span>发货前余额</span><strong>{{ formatMoney(productTotals.amount * (100 - Number(form.paymentPlan.advancePercent || 0)) / 100) }}</strong></div></div><label v-else class="form-field"><span>手工付款约定</span><textarea v-model.trim="form.paymentPlan.manualTerm" rows="3" :disabled="!stageEditable('payment')" /></label></div>
    </section>

    <section id="contract-stage-delivery" class="contract-stage-card" :class="{ complete: stageState('delivery').complete }" data-ai-stage="delivery">
      <button class="contract-stage-header" type="button" aria-controls="contract-stage-delivery-body" :aria-expanded="stageOpen.delivery" @click="toggleStage('delivery')"><span class="contract-stage-number" aria-hidden="true">6</span><span class="contract-stage-header-copy"><strong>发货信息</strong></span><span class="contract-stage-state" :class="stageState('delivery').tone">{{ stageState('delivery').label }}</span><ChevronDown :class="{ rotated: stageOpen.delivery }" aria-hidden="true" /></button>
      <div id="contract-stage-delivery-body" v-show="stageOpen.delivery" class="contract-stage-body"><div class="form-grid columns-2 contract-delivery-grid"><label><span>交货日期</span><input v-model="form.deliveryDate" type="date" aria-label="交货日期" :disabled="!stageEditable('delivery')" /></label><label><span>标准货期</span><input :value="`${contractStandardLeadDays} 天`" class="contract-delivery-readonly" aria-label="标准货期" readonly /></label><label><span>交货时间说明</span><input v-model.trim="form.deliveryInfo.leadTimeText" aria-label="交货时间说明" :disabled="!stageEditable('delivery')" /></label><label><span>收货地址和收货人信息</span><textarea v-model.trim="form.deliveryInfo.address" rows="2" aria-label="收货地址和收货人信息" :disabled="!stageEditable('delivery')" /></label><label><span>包装要求</span><textarea v-model.trim="form.deliveryInfo.packageRequirement" rows="3" aria-label="包装要求" :disabled="!stageEditable('delivery')" /></label><label><span>运输要求</span><textarea v-model.trim="form.deliveryInfo.transportRequirement" rows="3" aria-label="运输要求" :disabled="!stageEditable('delivery')" /></label></div></div>
    </section>

    <section id="contract-stage-clauses" class="contract-stage-card" :class="{ complete: stageState('clauses').complete }" data-ai-stage="clauses">
      <button class="contract-stage-header" type="button" aria-controls="contract-stage-clauses-body" :aria-expanded="stageOpen.clauses" @click="toggleStage('clauses')"><span class="contract-stage-number" aria-hidden="true">7</span><span class="contract-stage-header-copy"><strong>格式条款与归档</strong></span><span class="contract-stage-state" :class="stageState('clauses').tone">{{ stageState('clauses').label }}</span><ChevronDown :class="{ rotated: stageOpen.clauses }" aria-hidden="true" /></button>
      <div id="contract-stage-clauses-body" v-show="stageOpen.clauses" class="contract-stage-body"><div class="contract-clause-grid"><label v-for="field in clauseFields" :key="field.key"><span>{{ field.label }}</span><textarea v-model.trim="form.clauses[field.key]" rows="3" :disabled="!stageEditable('clauses')" /></label></div><div class="contract-archive-grid"><AttachmentUploadField id="detail-contract-attachments" v-model="form.attachmentsText" label="合同附件" name="contractAttachments" :disabled="!stageEditable('clauses')" /><AttachmentUploadField id="detail-order-attachments" v-model="form.orderAttachmentsText" label="订单附件" name="orderAttachments" :disabled="!stageEditable('clauses')" /><label><span>内部补充说明</span><textarea v-model.trim="form.internalData.reviewNote" rows="3" aria-label="内部补充说明" :disabled="!stageEditable('clauses')" /></label><label><span>其他说明</span><textarea v-model.trim="form.internalData.supplierPayment" rows="3" aria-label="其他说明" :disabled="!stageEditable('clauses')" /></label></div><div class="contract-stage-actions"><button class="secondary-button" type="button" data-ai-action="contract.preview" @click="openContractPreview"><FileText />预览合同</button><button class="secondary-button" type="button" data-ai-action="contract.export" @click="exportContract"><Download />导出草稿</button></div></div>
    </section>

    <div class="action-bar contract-document-actions"><button class="secondary-button" type="button" data-ai-action="contract.risk-check" @click="openRiskCheck"><ShieldCheck />风险项校验</button></div>
    <div v-if="editable" class="action-bar"><button class="secondary-button" type="button" :disabled="operationBusy" @click="save"><Save /> {{ contractAction === 'save' ? '保存中' : '保存草稿' }}</button><button class="primary-button" type="button" :disabled="operationBusy" @click="submit"><Send /> {{ contractAction === 'submit' ? '提交中' : '提交合同审批' }}</button></div>
    <div v-if="!readOnly && canEditContract && contract?.status === 'reviewing'" class="action-bar"><button class="danger-button" type="button" :disabled="operationBusy" data-ai-action="contract.cancel-submit" @click="openCancelSubmitDialog"><RotateCcw /> 取消提交</button><span class="form-hint">取消后未完成的审批任务会标记为已撤回，合同恢复为草稿。</span></div>

    <section v-for="review in reviews" :key="review.id" class="approval-flow" :class="{ 'risk-review': review.kind === 'risk', 'final-review': review.stageId === 'final' }">
      <div class="section-title-row"><div><h4>{{ review.category || review.kindLabel }}</h4><p>{{ review.reason || `${review.submittedBy || '系统'} 于 ${review.submittedAt.slice(0, 16)} 提交` }}</p></div><div class="row-actions"><StatusBadge :status="review.status" :label="review.statusLabel" /><button v-if="canHandleReview(review) && ['contract', 'risk'].includes(review.kind) && review.status === 'approved'" class="text-button" type="button" @click="openReturn(review)"><RotateCcw /> 退回修改</button><button v-if="canHandleReview(review) && review.status === 'pending'" class="text-button" type="button" @click="openAddLevel(review)"><Plus /> 追加审批</button></div></div>
  <div class="approval-levels"><article v-for="level in review.levels" :key="level.id" class="approval-level"><div><span class="sequence-dot">{{ level.sequence + 1 }}</span><strong>{{ level.name }}</strong><small>{{ level.approverDescription }} · {{ level.approvalMode }}</small></div><StatusBadge :status="level.status" :label="level.status === 'approved' ? '已通过' : level.status === 'rejected' ? '已驳回' : '待审批'" /><div v-for="task in level.tasks" :key="task.id" class="approval-task"><span>{{ task.assigneeName || task.assigneeRole }}</span><span>{{ task.actionBy || '尚未处理' }}<small v-if="task.note"> · {{ task.note }}</small></span><div v-if="canHandleTask(task) && task.status === 'pending' && review.status === 'pending'" class="row-actions"><button class="icon-button success" type="button" title="同意" @click="openDecision(task, 'approve')"><ThumbsUp /></button><button class="icon-button danger" type="button" title="驳回" @click="openDecision(task, 'reject')"><ThumbsDown /></button></div><StatusBadge v-else :status="task.status" :label="task.statusLabel" /></div></article></div>
    </section>
    <div v-if="!readOnly && canEditContract && contract?.status === 'approved'" class="action-bar"><button class="primary-button" type="button" :disabled="operationBusy" @click="openSignDialog"><FileSignature /> 登记合同签订</button></div>
    <div v-if="contract?.status === 'signed'" class="signed-notice"><Check /> 合同已签订{{ order.acceptanceBasis === 'preorder' ? '，已保留预订单先行生产进度。' : '，订单可进入接单流程。' }}</div>
    <div v-if="!readOnly && canEditContract && contract?.status === 'signed'" class="action-bar"><button class="danger-button" type="button" :disabled="operationBusy" @click="openVoidDialog('contract')"><Ban /> 申请合同作废</button><button v-if="order.preorderStatus === 'approved'" class="danger-button" type="button" :disabled="operationBusy" @click="openVoidDialog('preorder')"><Ban /> 申请预订单作废</button></div>
  </div>

  <ModalDialog v-if="preorderOpen" title="申请预订单先行执行" :busy="operationBusy" @close="requestWriteDialogClose('preorder')"><div class="form-grid columns-2"><p v-if="error" class="inline-alert is-error span-2" role="alert">{{ error }}</p><label class="span-2"><span>先行执行理由</span><textarea v-model.trim="preorderForm.reason" rows="3" /></label><label class="span-2"><span>业务结论</span><textarea v-model.trim="preorderForm.conclusion" rows="2" /></label><label class="span-2"><span>客户承诺证明（每行一个文件名或存储链接）</span><textarea v-model="preorderForm.proofFilesText" rows="3" /></label></div><template #footer><button class="secondary-button" type="button" :disabled="operationBusy" @click="requestWriteDialogClose('preorder')">取消</button><button class="primary-button" type="button" :disabled="operationBusy || !preorderForm.reason || !preorderForm.proofFilesText.trim()" @click="submitPreorder">{{ operationBusy ? '提交中' : '提交两级审批' }}</button></template></ModalDialog>
  <ModalDialog v-if="signOpen" title="登记合同签订" :busy="operationBusy" @close="requestWriteDialogClose('sign')"><div class="form-grid columns-2"><p v-if="error" class="inline-alert is-error span-2" role="alert">{{ error }}</p><label><span>签订日期</span><input v-model="signForm.signDate" type="date" /></label><label class="span-2"><span>签订合同文件（每行一个文件名或存储链接）</span><textarea v-model="signForm.signedFilesText" rows="4" /></label></div><template #footer><button class="secondary-button" type="button" :disabled="operationBusy" @click="requestWriteDialogClose('sign')">取消</button><button class="primary-button" type="button" :disabled="operationBusy || !signForm.signedFilesText.trim()" @click="sign"><FileSignature />{{ operationBusy ? '提交中' : '确认签订' }}</button></template></ModalDialog>
  <ModalDialog v-if="preorderVoidOpen || contractVoidOpen" :title="preorderVoidOpen ? '申请预订单作废' : '申请合同作废'" :busy="operationBusy" @close="requestWriteDialogClose('void')"><div class="form-grid columns-2"><p v-if="error" class="inline-alert is-error span-2" role="alert">{{ error }}</p><label class="span-2"><span>作废原因</span><textarea v-model.trim="voidForm.reason" rows="4" /></label></div><template #footer><button class="secondary-button" type="button" :disabled="operationBusy" @click="requestWriteDialogClose('void')">取消</button><button class="danger-button" type="button" :disabled="operationBusy || !voidForm.reason" @click="preorderVoidOpen ? submitPreorderVoid() : submitContractVoid()"><Ban />{{ operationBusy ? '提交中' : '提交作废审批' }}</button></template></ModalDialog>
  <ModalDialog v-if="decisionTarget" :title="decisionForm.decision === 'approve' ? '审批同意' : '审批驳回'" :busy="operationBusy" @close="requestWriteDialogClose('decision')"><div class="form-grid columns-2"><p v-if="error" class="inline-alert is-error span-2" role="alert">{{ error }}</p><label class="span-2"><span>审批意见</span><textarea v-model.trim="decisionForm.note" rows="4" /></label></div><template #footer><button class="secondary-button" type="button" :disabled="operationBusy" @click="requestWriteDialogClose('decision')">取消</button><button type="button" :class="decisionForm.decision === 'approve' ? 'primary-button' : 'danger-button'" :disabled="operationBusy || !decisionForm.note" @click="decide">{{ operationBusy ? '提交中' : '确认提交' }}</button></template></ModalDialog>
  <ModalDialog v-if="addLevelTarget" title="追加审批级别" :busy="operationBusy" @close="requestWriteDialogClose('level')"><div class="form-grid columns-2"><p v-if="error" class="inline-alert is-error span-2" role="alert">{{ error }}</p><label><span>审批级别名称</span><input v-model.trim="levelForm.name" /></label><label><span>审批人</span><select v-model="levelForm.assigneeId"><option value="">选择组织架构人员</option><option v-for="employee in approvalEmployees" :key="employee.id" :value="employee.id">{{ employee.name }}{{ employee.departments?.length ? ` · ${employee.departments.join(' / ')}` : '' }}</option></select></label><label><span>审批人说明</span><input v-model.trim="levelForm.approverDescription" /></label><label><span>审批方式</span><input v-model.trim="levelForm.approvalMode" /></label></div><template #footer><button class="secondary-button" type="button" :disabled="operationBusy" @click="requestWriteDialogClose('level')">取消</button><button class="primary-button" type="button" :disabled="operationBusy || !levelForm.name || !levelForm.assigneeId" @click="addLevel"><Plus />{{ operationBusy ? '提交中' : '确认追加' }}</button></template></ModalDialog>
  <ModalDialog v-if="returnTarget" title="退回合同阶段修改" :busy="operationBusy" @close="requestWriteDialogClose('return')"><div class="form-stack"><p v-if="error" class="inline-alert is-error" role="alert">{{ error }}</p><p class="form-hint">{{ returnTarget.category }}退回后，对应内容会解锁；保存修改后原阶段及受影响风险审批失效，必须重新提交。</p><label class="form-field"><span>退回原因</span><textarea v-model.trim="returnForm.reason" rows="4" /></label></div><template #footer><button class="secondary-button" type="button" :disabled="operationBusy" @click="requestWriteDialogClose('return')">取消</button><button class="danger-button" type="button" :disabled="operationBusy || !returnForm.reason" @click="returnStage"><RotateCcw />{{ operationBusy ? '提交中' : '确认退回' }}</button></template></ModalDialog>
  <ModalDialog v-if="riskCheckOpen" title="风险项校验" wide @close="closeRiskCheck">
    <div class="form-stack" data-ai-component="contract-risk-check">
      <p v-if="riskCheckLoading" class="form-hint" role="status">正在读取合同风险校验结果...</p>
      <p v-else-if="riskCheckError" class="inline-alert is-error" role="alert">{{ riskCheckError }}</p>
      <template v-else-if="riskCheck">
        <div class="summary-pills">
          <StatusBadge :status="riskCheck.submitted ? 'approved' : 'draft'" :label="riskCheck.submitted ? '已提交审核' : '未提交审核'" />
          <span class="tag" :class="riskCheck.customerMissing?.length ? 'urgent' : 'ok'">客户侧 {{ riskCheck.customerMissing?.length || 0 }} 项</span>
          <span class="tag" :class="riskCheck.internalMissing?.length ? 'warn' : 'ok'">内部 {{ riskCheck.internalMissing?.length || 0 }} 项</span>
          <span class="tag" :class="riskCheck.riskPending?.length ? 'running' : 'ok'">待处理风险 {{ riskCheck.riskPending?.length || 0 }} 项</span>
        </div>
        <div class="contract-notice-card"><strong>{{ riskCheck.canSubmit ? '当前内容已满足提交条件' : '发现需要补齐的内容' }}</strong><span v-if="riskCheck.blocking?.length">{{ riskCheck.blocking.join('；') }}</span><span v-else>后端校验未发现阻断项，可继续提交审核或查看审批状态。</span></div>
        <div class="table-scroll"><table class="data-table compact contract-risk-check-table"><thead><tr><th>状态</th><th>类别</th><th>校验说明</th></tr></thead><tbody><tr v-for="row in riskRows" :key="`${row.category}-${row.key || row.riskId}`"><td><span class="tag" :class="row.statusTone === 'danger' ? 'urgent' : row.statusTone === 'warning' ? 'warn' : row.statusTone === 'success' ? 'ok' : row.statusTone === 'muted' ? 'previous' : 'running'">{{ row.status }}</span></td><td><strong>{{ row.category }}</strong></td><td>{{ row.detail || row.label || '-' }}</td></tr><tr v-if="!riskRows.length"><td colspan="3" class="empty-table">当前合同没有发现需要提示的风险项。</td></tr></tbody></table></div>
        <div v-if="riskCheck.stageReviews?.length" class="risk-check-stage-list"><span v-for="stage in riskCheck.stageReviews" :key="stage.stageId"><b>{{ stage.label }}</b><StatusBadge :status="stage.status" :label="stage.statusLabel" /></span></div>
      </template>
    </div>
    <template #footer><button class="secondary-button" type="button" @click="closeRiskCheck">关闭</button><button v-if="!readOnly && canEditContract && riskCheck?.contractStatus === 'reviewing'" class="danger-button" type="button" :disabled="operationBusy" @click="closeRiskCheck(); openCancelSubmitDialog()"><RotateCcw /> 取消提交</button></template>
  </ModalDialog>
  <ModalDialog v-if="cancelSubmitOpen" title="取消提交审核" :busy="operationBusy" @close="requestWriteDialogClose('cancel-submit')"><div class="form-stack"><p class="form-hint">取消后合同恢复为草稿，未完成的阶段审核和审批任务会标记为已撤回；已完成的审批历史仍会保留。</p><p v-if="error" class="inline-alert is-error" role="alert">{{ error }}</p></div><template #footer><button class="secondary-button" type="button" :disabled="operationBusy" @click="requestWriteDialogClose('cancel-submit')">继续审核</button><button class="danger-button" type="button" :disabled="operationBusy" @click="cancelSubmit"><RotateCcw />{{ operationBusy ? '处理中' : '确认取消提交' }}</button></template></ModalDialog>
  <InternalProductCatalogDialog
    :open="productPickerOpen"
    :existing-product-ids="existingContractProductIdentities"
    :max-selections="productPickerTarget ? 1 : 0"
    @add="addCatalogProducts"
    @close="closeProductPicker"
  />
  <ContractPreviewDialog ref="previewRef" :open="previewOpen" :order="order" :contract="previewContract" :filename="`${order.orderNo || '销售合同'}-合同`" @close="previewOpen = false" />
  <ContractExportDialog :open="exportOpen" :order="order" :contract="previewContract" @close="exportOpen = false" @confirm="confirmContractExport" />
  <ModalDialog
    v-if="feeBudgetTarget"
    :title="`${feeBudgetTarget.name || '费用'}预算计算`"
    wide
    @close="closeContractFeeBudget"
  >
    <div class="fee-budget-board" data-ai-component="contract-fee-budget-calculator">
      <p class="form-hint">计算结果会写入当前合同的预算和公式；临时体积、单价只属于本次合同，不会修改产品库或全局设置。</p>
      <div class="fee-budget-input-grid">
        <label v-if="feeBudgetMode === 'transport'"><span>运输距离（公里）</span><input v-model.number="feeBudgetDraft.distance" type="number" min="0" step="0.01" aria-label="运输距离（公里）" /></label>
        <label v-if="feeBudgetMode === 'transport'"><span>每公里单价（元/公里）</span><input v-model.number="feeBudgetDraft.kmPrice" type="number" min="0" step="0.01" aria-label="每公里单价" /></label>
        <label v-if="feeBudgetMode === 'unload' || feeBudgetMode === 'stairs'"><span>{{ feeBudgetUnitLabel(feeBudgetMode) }}</span><input v-model.number="feeBudgetDraft.unitPrice" type="number" min="0" step="0.01" aria-label="体积单价" /></label>
        <label v-if="feeBudgetMode === 'debug'"><span>上门调试差旅费（元）</span><input v-model.number="feeBudgetDraft.travelFee" type="number" min="0" step="0.01" aria-label="上门调试差旅费" /></label>
        <label v-if="feeBudgetMode === 'manual'"><span>预算金额（元）</span><input v-model.number="feeBudgetDraft.manualAmount" type="number" min="0" step="0.01" aria-label="手工预算金额" /></label>
      </div>
      <div class="fee-budget-summary" aria-live="polite"><span>体积合计 <strong>{{ Number(feeBudgetCalculation?.totalVolume || 0).toFixed(3) }} m³</strong></span><span>重量合计 <strong>{{ Number(feeBudgetCalculation?.totalWeight || 0).toFixed(2) }} kg</strong></span><span>预算金额 <strong>¥{{ Number(feeBudgetCalculation?.amount || 0).toFixed(2) }}</strong></span></div>
      <div v-if="feeBudgetRows.length" class="table-scroll fee-budget-table-wrap">
        <table class="data-table compact fee-budget-table">
          <thead><tr><th>产品</th><th>数量</th><th>单件体积（m³）</th><th v-if="feeBudgetMode === 'transport'">单件重量（kg）</th><th v-if="feeBudgetMode === 'install' || feeBudgetMode === 'debug'">服务单价</th><th>小计</th><th>来源</th></tr></thead>
          <tbody>
            <tr v-for="row in feeBudgetRows" :key="row.lineId"><td><strong>{{ feeBudgetProductName(row) }}</strong><small>{{ row.line.productCode || row.line.productNo || '无编码' }}</small></td><td>{{ row.quantity }} {{ row.unit }}</td><td><input v-model.number="feeBudgetTemp(row).volume" type="number" min="0" step="0.001" :aria-label="`${feeBudgetProductName(row)}单件体积`" /></td><td v-if="feeBudgetMode === 'transport'"><input v-model.number="feeBudgetTemp(row).weight" type="number" min="0" step="0.01" :aria-label="`${feeBudgetProductName(row)}单件重量`" /></td><td v-if="feeBudgetMode === 'install' || feeBudgetMode === 'debug'"><input v-model.number="feeBudgetTemp(row)[feeBudgetMode === 'debug' ? 'debugUnitPrice' : 'installUnitPrice']" type="number" min="0" step="0.01" :aria-label="`${feeBudgetProductName(row)}服务单价`" /></td><td>¥{{ Number((feeBudgetMode === 'install' || feeBudgetMode === 'debug') ? row.serviceSubtotal : row.volumeSubtotal).toFixed(2) }}</td><td><small>{{ (feeBudgetMode === 'install' || feeBudgetMode === 'debug') ? feeBudgetSourceText(row) : (row.missingVolume ? '临时输入或默认值' : '来自产品资料') }}</small></td></tr>
          </tbody>
        </table>
      </div>
      <p class="fee-budget-formula" data-ai-status="fee-budget-formula">{{ feeBudgetCalculation?.formulaDetail || '请输入计算参数' }}</p>
    </div>
    <template #footer><button class="secondary-button" type="button" @click="closeContractFeeBudget">取消</button><button class="primary-button" type="button" @click="saveContractFeeBudget"><Calculator /> 回填预算</button></template>
  </ModalDialog>
</template>

<style scoped>
.stage-inline-note {
  margin: 8px 0 0;
  border-left: 3px solid #93c5fd;
  padding: 7px 9px;
  background: #f8fbff;
  color: #64748b;
  font-size: 11px;
  line-height: 1.55;
}

.checkbox-field {
  display: inline-flex;
  min-height: 34px;
  align-items: center;
  gap: 5px;
  color: #64748b;
  font-size: 11px;
  white-space: nowrap;
}

.checkbox-field input {
  width: 15px;
  height: 15px;
  margin: 0;
  accent-color: #2563eb;
}
</style>
