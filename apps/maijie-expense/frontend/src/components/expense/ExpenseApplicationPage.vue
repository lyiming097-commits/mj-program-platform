<script setup>
import ExpenseCategoryPicker from "./ExpenseCategoryPicker.vue";
import ExpenseBulkActions from './ExpenseBulkActions.vue';
import ExpenseBulkEditDialog from './ExpenseBulkEditDialog.vue';
import { useExpenseBulkSelection } from '@/composables/useExpenseBulkSelection';
import { applyExpenseBulkEdit, expenseSelectionKey, EXPENSE_SELECTION_COLUMN } from '@/utils/expenseBulkEdit';
import PlatformConfirmDialog from '@platform-ui/PlatformConfirmDialog.vue';
import { isMileageCategory, effectiveExpenseCategories, expenseCategoryCompatibilityError, expenseAmountCompatibilityError, expenseCategoryEditCompatibilityError, expenseCategoryNeedsSelection, selectExpenseCategory, fillExpenseAccountingSubject } from "@/utils/expenseCategories";
import ExpenseAccountingDepartmentCell from "./ExpenseAccountingDepartmentCell.vue";
import ExpenseDepartmentAllocationCell from "./ExpenseDepartmentAllocationCell.vue";
import ExpenseOwnershipFields from "./ExpenseOwnershipFields.vue";
import ExpenseAccountingDepartmentField from "./ExpenseAccountingDepartmentField.vue";
import ExpenseItemBearersField from "./ExpenseItemBearersField.vue";
import { accountingDepartmentCompatibilityError, defaultExpenseBearer, expenseDepartmentAllocations, expenseOwnershipError, expenseOwnershipValue, selectExpenseOwnership, syncFullExpenseBearer } from "@/utils/accountingDepartment";
import { useExpenseTableWidth } from "@/composables/useExpenseTableWidth";
import { otherTaxCompatibilityError } from "@/utils/otherInvoiceTax";
import ExpenseMatterGroupDialog from "./ExpenseMatterGroupDialog.vue";
import ExpenseMatterGroupSelect from "./ExpenseMatterGroupSelect.vue";
import { createExpenseMatterGroup, matterGroupNameError, matterGroupsCompatibilityError } from "@/utils/expenseMatterGroups";
import ExpenseCategoryLabel from "./ExpenseCategoryLabel.vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowRef, useTemplateRef, watch } from "vue";
import { ChevronRight, CircleCheck, Copy, Info, LogOut, MessageSquareWarning, Plus, Save, Send, TriangleAlert, X } from "lucide-vue-next";

import { apiGet } from "@/api";
import ExpenseAttachmentPreview from "@/components/expense/ExpenseAttachmentPreview.vue";
import ExpenseItemFileLink from "./ExpenseItemFileLink.vue";
import ExpenseDuplicateReview from "@/components/expense/ExpenseDuplicateReview.vue";
import ExpenseEmployeePicker from "@/components/expense/ExpenseEmployeePicker.vue";
import ExpenseApplicationAmountInput from "./ExpenseApplicationAmountInput.vue";
import { applicationAmountFor, applicationAmountsError, applicationAmountsCompatibilityError } from "@/utils/applicationAmounts";
import ExpenseItemDrawer from "@/components/expense/ExpenseItemDrawer.vue";
import ExpensePagination from "@/components/expense/ExpensePagination.vue";
import ExpenseLineItem from "@/components/expense/ExpenseLineItem.vue";
import ExpenseSelect from "@/components/expense/ExpenseSelect.vue";
import ExpenseUploadZone from "@/components/expense/ExpenseUploadZone.vue";
import ExpenseInlineDescription from "./ExpenseInlineDescription.vue";
import ExpenseTableDateSort from "./ExpenseTableDateSort.vue";
import PlatformTableFilterMenu from "@platform-ui/PlatformTableFilterMenu.vue";
import { EXPENSE_FINANCE_COLUMNS, EXPENSE_FILE_COLUMNS, EXPENSE_APPROVAL_MONEY_FIELDS, EXPENSE_DETAILS_COLUMN, accountingInvoiceAmount, defaultExpenseAccountingSubject,
  expenseAccountingSubject, expenseAccountingSubjectFilterKey, expenseAccountingSubjectOptionsFor, expenseCategoryFilterKey, expenseCategoryOptionsFor, expenseColumnStyle, sortExpenseEntries } from "@/utils/expenseItemTable";
import { RAIL_PAPER, RAIL_ELECTRONIC, normalizeTaxMeta, reconcileInvoiceTax, travelTaxRulesCompatibilityError } from "@/utils/railInvoiceTax";
import { initializeAirConfirmations } from "@/utils/otherInvoiceTax";
import { isInvoiceOcrFile, readInvoiceReceipt, useInvoiceOcr } from "@/composables/useInvoiceOcr";
import { subjectOptionsFor, subjectDefaultsFor } from "@/utils/informationCatalogs";
import { provide } from "vue";
import ExpenseAccountingSubjectField from "./ExpenseAccountingSubjectField.vue";
import ExpenseAttributionFields from "./ExpenseAttributionFields.vue";
import { useExpensePagination } from "@/composables/useExpensePagination";
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from "@/data/expenseSeed";
import { downloadExpenseTemplate, expenseItemFromWorkbookRow, isExpenseWorkbook, parseExpenseWorkbook } from "@/utils/expenseWorkbook";
import { formatCurrency, sumBy } from "@/utils/formatters";
import { claimReturnNotice } from "@/utils/expenseReturnNotice";
import { createHorizontalScrollSync } from "@/utils/horizontalScrollSync";
import { duplicateReviewEvidence } from "@/utils/duplicateReview";
import { duplicateInvoicePair, findInvoiceDuplicate, findReceiptDuplicate, receiptFingerprint, receiptFingerprintIndex, rememberReceiptFingerprint } from "@/utils/invoiceDuplicates";
import { mergeReplacementInvoice, clearInvoiceRecognition, expenseImportNotice, expenseRecognitionFilterOptions, expenseRecognitionState, mergeInvoiceBuyerDefault, mergeInvoiceRecognition } from "@/utils/invoiceRecognition";
import { evaluateInvoiceDeduction, invoiceDeductionState, invoiceTypeForCategory } from "@/utils/invoiceTax";
import { expenseAttributionLabel, expenseAttributionCompatibilityError, expenseDepartmentId, expenseDepartmentManager, flattenExpenseDepartments as flattenDepartments } from "@/utils/expenseAttribution";
import { expenseRecipients } from "@/utils/expenseRecipients";
import { invoiceBuyerCheck } from "@/utils/invoiceBuyer";
import { expenseRangeDays, expenseRangeError } from "@/utils/expenseDateRange";
import { inspectInvoiceBatch } from "@/utils/invoiceUploadBatch";
import { CASH_SUBJECT_OPTIONS, cashSubjectError, invoiceReceiptRequired, invoiceDetailsRequired, cashInvoiceCompatibilityError } from "@/utils/expenseCashSubject";

const applicationMoneyColumns = EXPENSE_FINANCE_COLUMNS.filter(column => column.money)
  .map(column => ({ ...column, field: EXPENSE_APPROVAL_MONEY_FIELDS[column.key] || column.key }));
const expenseItemsTable = useTemplateRef("expenseItemsTable");
const measuredTableWidth = useExpenseTableWidth(expenseItemsTable);

const props = defineProps({
  session: { type: Object, default: () => ({}) },
  claim: { type: Object, default: null },
  resetKey: { type: Number, default: 0 },
});

const emit = defineEmits(["dirty-change", "busy-change", "save", "submit", "new-claim"]);
const confirmed = shallowRef(false);
const invoiceSectionHeading = useTemplateRef("invoiceSectionHeading");
const claimRevision = shallowRef(undefined);
const uploadProgress = shallowRef(null);
const uploadProgressPercentage = computed(() => uploadProgress.value?.total
  ? Math.min(100, Math.round(uploadProgress.value.done / uploadProgress.value.total * 100))
  : 0);
const importBusy = shallowRef(false);
const formError = shallowRef("");
const showRequiredErrors = shallowRef(false);
const statusMessage = shallowRef("");
const skippedImportProblems = shallowRef([]);
const duplicateReviews = computed(() => skippedImportProblems.value.filter(problem => problem.review).map(problem => problem.review));
const otherImportProblems = computed(() => skippedImportProblems.value.filter(problem => !problem.review));
const duplicateReviewOpen = shallowRef(false);
const saving = shallowRef(false);
const referencesReady = shallowRef(false);
const replaceCashSubject = shallowRef(false);
const currentDraftId = shallowRef(`draft-${Date.now()}`);
const tableDesktop = shallowRef(false);
const bulkField = shallowRef(''), bulkDialogDirty = shallowRef(false);
const bulkDeleteKeys = shallowRef(null);
let tableDesktopMedia;
function updateTableDesktop() { tableDesktop.value = tableDesktopMedia.matches; }
const previewFiles = shallowRef(null);
const expenseDetailIndex = shallowRef(-1);
const ownershipDialogDirty = shallowRef(false);
const detailBearerDialogOpen = shallowRef(false);
const removeExpenseIndex = shallowRef(-1);
const expenseTableViewport = useTemplateRef("expenseTableViewport");
const expenseTableScrollbar = useTemplateRef("expenseTableScrollbar");
const expenseTableHeading = useTemplateRef("expenseTableHeading");
const expenseHeadingOffset = shallowRef(0);
const expenseMatterFilter = shallowRef("");
const desktopCategoryFilter = shallowRef("");
const accountingSubjectFilter = shallowRef("");
const expenseDateSort = shallowRef("none");
const expenseCategoryFilter = shallowRef("all");
const expenseRecognitionFilter = shallowRef("all");
const expenseDeductionFilter = shallowRef("all");
const serverCategoryDefinitions = ref([]);
const serverCategoryCatalogVersion = ref(0);
const categoryDefinitions = ref(EXPENSE_CATEGORY_DEFINITIONS.map((item) => ({ ...item })));
const invoiceTitles = ref(INVOICE_TITLES.map((item) => ({ ...item })));
const accountingSubjectSupported = computed(() => props.session?.expenseAccountingSubjectVersion >= 1);
const informationDirectory = shallowRef(null);
provide('expense-category-definitions', categoryDefinitions);
const accountingSubjectOptions = computed(() => subjectOptionsFor(informationDirectory.value ?? props.session));
const accountingSubjectDefaults = computed(() => subjectDefaultsFor(informationDirectory.value ?? props.session, null, accountingSubjectOptions.value));
provide('expense-classification-subjects', accountingSubjectOptions);
provide('expense-classification-defaults', accountingSubjectDefaults);
function automaticAccountingSubject(category) {
  return defaultExpenseAccountingSubject(category, accountingSubjectDefaults.value);
}
function effectiveAccountingSubject(item) {
  return expenseAccountingSubject(item, accountingSubjectDefaults.value);
}
function setAccountingSubject(item, subject) {
  item.accountingSubject = subject;
}
const employees = ref([]);
const departments = ref([]);
const applicantEmployee = computed(() => employees.value.find((item) => item.id === String(props.session?.userId || "")));
let draftGeneration = 0;
let disposed = false;
const form = reactive(createInitialForm());
// Changing the claim's account changes receipt obligation, never receipt data.
watch(() => form.cashSubject, subject => {
  if (tableDesktop.value && subject) {
    form.items.forEach(item => { item.cashSubject = subject; });
    clearMessages();
  }
}, { flush: "sync" });
const datesRequired = shallowRef(false);
const cashSubjectValidation = computed(() => tableDesktop.value && datesRequired.value ? cashSubjectError(form.cashSubject) : "");
const rangeDays = computed(() => expenseRangeDays(form.expenseStartDate, form.expenseEndDate));
const rangeError = computed(() => expenseRangeError(form.expenseStartDate, form.expenseEndDate, datesRequired.value));
const rangeHint = computed(() => rangeError.value || (props.claim?.travelDays && !form.expenseStartDate && !form.expenseEndDate
  ? `原记录 ${props.claim.travelDays} 天，请补充费用日期。` : ""));
function changeExpenseDate(key, value) {
  form[key] = value;
  form.travelDays = rangeDays.value ?? "";
}
function dateRangeCompatibilityError() {
  if ((form.expenseStartDate || form.expenseEndDate) && !(props.session?.expenseDateRangeVersion >= 1)) {
    return "费用日期范围正在预览，配套后端发布后可保存；当前填写内容会保留在此页面。";
  }
  return expenseRangeError(form.expenseStartDate, form.expenseEndDate);
}
const { recognizeInvoice } = useInvoiceOcr();
let cleanSnapshot = serializeForm();
let noticeTimer = null;

const applicantName = computed(() => props.session?.name || props.session?.userId || "当前用户");
const projectSearchKey = computed(() => `${props.session?.userId || ""}:${props.session?.actorUserId || ""}`);
const returnedIssueItems = computed(() => props.claim?.status === "returned" && Array.isArray(props.claim?.returnItems) ? props.claim.returnItems : []);
const returnedNotice = computed(() => props.claim?.status === "returned" ? claimReturnNotice(props.claim) : null);
const returnedIssuesById = computed(() => new Map(returnedIssueItems.value.map((item) => [String(item.id || ""), item])));
const categoryOptions = computed(() => categoryDefinitions.value.filter((item) => item.enabled !== false && !item.legacyOnly).map((item) => item.name));
function withHistoricalOption(options, id, label) {
  if (label && !options.some((row) => row.value === id)) return [...options, { value: id, label: `${label}（请重新选择）`, disabled: true }];
  return options;
}
const companyOptions = computed(() => withHistoricalOption(invoiceTitles.value.filter((item) => item.enabled !== false)
  .map((item) => ({ value: String(item.id), label: item.name })), form.companyId, form.company));
const companySelection = computed({
  get: () => form.companyId,
  set: (id) => { const item = invoiceTitles.value.find((row) => String(row.id) === id); if (item) { form.companyId = id; form.company = item.name; } },
});
const departmentOptions = computed(() => withHistoricalOption(departments.value.map((item) => ({ value: item.id, label: item.path || item.name })),
  form.bearerDepartmentId, form.bearerDepartment));
const departmentSelection = computed({
  get: () => form.bearerDepartmentId,
  set: (id) => {
    const item = departments.value.find((row) => row.id === id);
    if (!item || form.bearerDepartmentId === id) return;
    form.bearerDepartmentId = id;
    form.bearerDepartment = item.name;
    if (tableDesktop.value) {
      const manager = expenseDepartmentManager(departments.value, employees.value, id);
      form.bearerId = manager?.id || "";
      form.bearer = manager?.name || "";
    }
  },
});
const bearerEmployeeId = computed({
  get: () => form.bearerId,
  set: (id) => {
    const employee = employees.value.find((item) => item.id === id);
    if (!employee) return;
    form.bearer = employee.name;
    form.bearerId = employee.id;
    if (tableDesktop.value) {
      const current = departments.value.find(item => item.id === form.bearerDepartmentId);
      if (current?.managerIds.includes(id) || expenseDepartmentManager(departments.value, employees.value, current?.id)?.id === id) return;
    }
    form.bearerDepartment = employee.department;
    form.bearerDepartmentId = employee.departmentId;
  },
});
const bearerLabel = computed(() => [form.bearer, form.bearerDepartment].filter(Boolean).join(" · "));
const recipientSelection = computed({
  get: () => form.recipients.length === 1 ? form.recipients[0].id : "",
  set: (id) => {
    const employee = employees.value.find(item => item.id === id);
    if (!employee) return;
    form.recipients = [{ id: employee.id, name: employee.name }];
    form.recipientId = employee.id;
    form.recipient = employee.name;
  },
});
const recipientLabel = computed(() => form.recipients.map(item => item.name).join("、"));
const invoiceBuyerProblems = computed(() => tableDesktop.value ? form.items.flatMap((item, index) => {
  if (['queued', 'recognizing'].includes(item.recognitionStatus) || !(item.receiptFiles?.length || item.invoiceNo)) return [];
  const check = invoiceBuyerCheck(item, form.company);
  return check.error ? [{ index, message: check.message }] : [];
}) : []);
const defaultDepartmentBearer = computed(() => {
  const id = applicantEmployee.value?.departmentId || expenseDepartmentId(departments.value, form.department);
  return defaultExpenseBearer(departments.value, employees.value, id);
});
const applicantDepartmentManager = computed(() => {
  const id = expenseDepartmentId(departments.value, form.department, applicantEmployee.value?.departmentId, form.bearerDepartmentId);
  return expenseDepartmentManager(departments.value, employees.value, id)?.name || "";
});

function applyDesktopBearerDefaults(applicant) {
  if (!form.bearerDepartment && !form.bearerDepartmentId) {
    const department = departments.value.find((item) => item.id === applicant?.departmentId);
    form.bearerDepartment = department?.name || "";
    form.bearerDepartmentId = department?.id || "";
  }
  if (!form.bearer && !form.bearerId) {
    const bearer = expenseDepartmentManager(departments.value, employees.value, form.bearerDepartmentId) || applicant;
    form.bearer = bearer?.name || "";
    form.bearerId = bearer?.id || "";
  }
}

function applyApplicantExpenseDefaults(employee) {
  form.department = employee?.department || "";
  if (tableDesktop.value) {
    form.bearer = "";
    form.bearerId = "";
    form.bearerDepartment = "";
    form.bearerDepartmentId = "";
    applyDesktopBearerDefaults(employee);
    return;
  }
  form.bearerDepartment = form.department;
  form.bearerDepartmentId = employee?.departmentId || "";
  if (employee) bearerEmployeeId.value = employee.id;
}
const totalAmount = computed(() => sumBy(form.items, (item) => item.amount));
const totalTax = computed(() => sumBy(form.items, (item) => applicationAmountFor(item, "deductibleTax", form.company)));
const uploadedInvoiceCount = computed(() => sumBy(form.items, (item) => item.receiptFiles?.length || 0));
const invoiceSummary = computed(() => {
  const counts = { complete: 0, pending: 0, recognizing: 0 };
  for (const item of form.items) {
    const state = expenseRecognitionState(item).value;
    if (["not_required", "queued"].includes(state)) continue;
    const group = ["recognized", "filled"].includes(state) ? "complete" : state === "recognizing" ? "recognizing" : "pending";
    counts[group] += 1;
  }
  return counts;
});
const companyRequired = computed(() => form.items.some((item) => item.requiresInvoice));
const ocrBusy = computed(() => importBusy.value || form.items.some((item) => ["queued", "recognizing"].includes(item.recognitionStatus)));
const selectedExpenseItem = computed(() => form.items[expenseDetailIndex.value] || null);
const selectedExpenseReturnReason = computed(() => returnReasonForItem(expenseDetailIndex.value));
const expenseCategoryFilterOptions = computed(() => [
  { value: "all", label: tableDesktop.value ? "全部" : "全部费用类型" },
  ...[...new Set(form.items.map((item) => item.category).filter(Boolean))].map((value) => ({ value, label: value })),
]);
const matterFilterOptions = computed(() => [...form.matterGroups.map(group => ({ value: group.id, label: group.name })),
  { value: "unassigned", label: "未分组" }]);
const desktopCategoryOptions = computed(() => expenseCategoryOptionsFor(form.items));
const accountingSubjectFilterOptions = computed(() => expenseAccountingSubjectOptionsFor(form.items.map(effectiveAccountingSubject)));
const recognitionFilterOptions = computed(() => expenseRecognitionFilterOptions(form.items));
const expenseRows = computed(() => form.items.map((item, index) => ({ item, index, deduction: invoiceDeductionState(item, { company: form.company }) })));
const deductionFilterOptions = computed(() => [
  { value: "all", label: "全部抵扣状态" },
  ...Array.from(new Map(expenseRows.value.map(({ deduction }) => [deduction.statusCode, deduction.status])), ([value, label]) => ({ value, label })),
]);

function hasReturnedItemIssue(index) {
  return Boolean(returnReasonForItem(index));
}

function returnReasonForItem(index) {
  const item = form.items[index];
  const issue = item ? returnedIssuesById.value.get(`item:${item.stableId || item.id}`) : null;
  return issue ? String(issue.note || props.claim?.returnNote || "请根据审批意见修改这条费用。") : "";
}
function createInitialForm() {
  const name = props.session?.name || props.session?.userId || "当前用户";
  return {
    reason: "",
    company: "",
    companyId: "",
    cashSubject: "",
    department: "",
    applicant: name,
    bearer: name,
    bearerId: String(props.session?.userId || ""),
    bearerDepartment: "",
    bearerDepartmentId: "",
    recipient: name,
    recipientId: String(props.session?.userId || ""),
    recipients: [{ id: String(props.session?.userId || ""), name }],
    travelDays: "",
    expenseStartDate: "",
    expenseEndDate: "",
    note: "",
    matterGroups: [],
    items: [],
  };
}

function serializeForm() {
  return JSON.stringify({ confirmed: confirmed.value, replaceCashSubject: replaceCashSubject.value, form });
}

function createExpenseItem(overrides = {}) {
  return mergeInvoiceBuyerDefault({
    id: `line-${Date.now()}-${Math.random().toString(16).slice(2)}`,
    matterGroupId: "",
    category: tableDesktop.value ? "" : categoryOptions.value[0] || "",
    cashSubject: "",
    date: "",
    invoiceDate: "",
    description: "",
    buyerName: "",
    expenseAttribution: "",
    projectId: "",
    projectName: "",
    buyerNameFromCompany: false,
    amount: "",
    invoiceType: "增值税电子普通发票",
    invoiceAmount: "",
    amountWithoutTax: "",
    taxAmount: "",
    deductibleTax: 0,
    invoiceNo: "",
    requiresInvoice: true,
    receiptFiles: [],
    supplementFiles: [],
    routeFiles: [],
    origin: "",
    destination: "",
    distance: 0,
    mileageRate: 0.45,
    recognized: false,
    recognitionStatus: "idle",
    recognitionConfidence: 0,
    recognitionMissingFields: [],
    recognitionMessage: "",
    ...overrides,
    calculationCategory: overrides.calculationCategory ?? overrides.category ?? (tableDesktop.value ? "" : categoryOptions.value[0] || ""),
    accountingSubject: overrides.accountingSubject || "",
  }, form.company, { enabled: !tableDesktop.value });
}

async function loadClaim(claim) {
  if (!claim) return;
  showRequiredErrors.value = false;
  datesRequired.value = false;
  if (claim.id !== currentDraftId.value) {
    resetDesktopExpenseFilters();
    expenseDateSort.value = "none";
    skippedImportProblems.value = [];
    duplicateReviewOpen.value = false;
  }
  draftGeneration += 1;
  matterDialog.value = null;
  replaceCashSubject.value = false;
  const cashSubjects = new Set((claim.items || []).map(item => item.cashSubject || ""));
  const recipients = expenseRecipients(claim);
  Object.assign(form, {
    reason: claim.reason || "",
    company: claim.company || "",
    companyId: claim.companyId || "",
    cashSubject: claim.cashSubject ?? (cashSubjects.size === 1 ? [...cashSubjects][0] : ""),
    department: claim.department || "",
    applicant: claim.applicant || applicantName.value,
    bearer: claim.bearer || applicantName.value,
    bearerId: claim.bearerId || "",
    bearerDepartment: claim.bearerDepartment || "",
    bearerDepartmentId: claim.bearerDepartmentId || "",
    recipient: recipients[0]?.name || "",
    recipientId: recipients[0]?.id || "",
    recipients,
    travelDays: claim.travelDays || "",
    expenseStartDate: claim.expenseStartDate || "",
    expenseEndDate: claim.expenseEndDate || "",
    note: claim.note || "",
    matterGroups: (claim.matterGroups || []).map(group => ({ ...group })),
  });
  form.items.splice(0, form.items.length, ...(claim.items || []).map((item) => createExpenseItem({
    ...item,
    cashSubject: tableDesktop.value && form.cashSubject ? form.cashSubject : item.cashSubject,
    receiptFiles: (item.receiptFiles || []).map((file) => ({ ...file })),
    supplementFiles: (item.supplementFiles || []).map((file) => ({ ...file })),
    routeFiles: (item.routeFiles || []).map((file) => ({ ...file })),
  })));
  currentDraftId.value = claim.id;
  claimRevision.value = claim.revision;
  confirmed.value = true;
  resolveLegacyIdentities();
  clearMessages();
  await markClean();
}

function employeeDepartment(employee) {
  const department = Array.isArray(employee.departments) ? employee.departments.find((item) => item && typeof item === "object") : null;
  return String(department?.name || employee.departmentName || "");
}

function normalizeEmployee(employee) {
  const id = String(employee.userId ?? employee.id ?? "").trim();
  return {
    id, name: String(employee.name ?? employee.rawName ?? id), department: employeeDepartment(employee),
    departmentId: String(employee.departments?.[0]?.deptId || employee.departments?.[0]?.id || ""),
    pinyin: String(employee.pinyin || ""), pinyinInitials: String(employee.pinyinInitials || ""),
  };
}

function resolveLegacyIdentities() {
  if (!referencesReady.value) return;
  for (const [nameKey, idKey, rows] of [["company", "companyId", invoiceTitles.value], ["bearer", "bearerId", employees.value],
    ["recipient", "recipientId", employees.value], ["bearerDepartment", "bearerDepartmentId", departments.value]]) {
    if (form[idKey]) continue;
    const matches = rows.filter((row) => row.name === form[nameKey]);
    if (matches.length === 1) form[idKey] = String(matches[0].id);
  }
  for (const recipient of form.recipients) {
    if (recipient.id) continue;
    const matches = employees.value.filter(item => item.name === recipient.name);
    if (matches.length === 1) recipient.id = matches[0].id;
  }
  if (tableDesktop.value) {
    applyDesktopBearerDefaults(applicantEmployee.value);
  }
}

async function loadReferenceData() {
  referencesReady.value = false;
  const initialSnapshot = serializeForm();
  try {
    const [categoryResponse, titleResponse, directoryResponse] = await Promise.all([
        apiGet("/api/maijie-expense/settings/config/expense-categories"),
        apiGet("/api/maijie-expense/settings/config/invoice-titles"),
        apiGet("/api/maijie-expense/directory"),
      ]);
    if (disposed) return;
    serverCategoryDefinitions.value = Array.isArray(categoryResponse.data) ? categoryResponse.data : [];
    serverCategoryCatalogVersion.value = Number(categoryResponse.expenseCategoryCatalogVersion || 0);
    categoryDefinitions.value = effectiveExpenseCategories(serverCategoryDefinitions.value, categoryResponse);
    informationDirectory.value = categoryResponse.expenseAccountingSubjects ? categoryResponse : null;
    invoiceTitles.value = Array.isArray(titleResponse.data) ? titleResponse.data : [];
    employees.value = (directoryResponse.employees || []).map(normalizeEmployee).filter((item) => item.id);
    departments.value = flattenDepartments(directoryResponse.departments || []);
    const untouched = serializeForm() === initialSnapshot;
    if (!form.company) companySelection.value = companyOptions.value[0]?.value || "";
    if (!props.claim) {
      applyApplicantExpenseDefaults(applicantEmployee.value);
    }
    referencesReady.value = true;
    resolveLegacyIdentities();
    if (untouched) await markClean();
  } catch (error) {
    formError.value = error instanceof Error ? error.message : "报销基础配置加载失败";
  }
}

function clearMessages() {
  formError.value = "";
  statusMessage.value = "";
}

async function setConfirmed() {
  clearMessages();
  datesRequired.value = true;
  const error = validateBaseInfo();
  if (error) {
    formError.value = error;
    return;
  }
  confirmed.value = true;
  if (tableDesktop.value) {
    await nextTick();
    invoiceSectionHeading.value?.focus({ preventScroll: true });
  }
}

function validateBaseInfo() {
  if (!form.reason.trim()) return "请填写报销事由。";
  if (!form.company) return "请选择公司抬头。";
  if (form.recipients.length > 1) return tableDesktop.value ? "请选择一位收款人。" : "请在桌面端重新选择一位收款人。";
  if (tableDesktop.value) {
    if (!referencesReady.value) return "报销基础配置尚未加载完成，请稍后重试。";
    if (!form.recipients.length) return "请选择一位收款人。";
    const cashError = cashSubjectError(form.cashSubject);
    if (cashError) return cashError;
    return expenseRangeError(form.expenseStartDate, form.expenseEndDate, true);
  }
  if (!form.bearer.trim()) return "请选择费用承担人。";
  if (!form.bearerDepartment) return "请选择承担部门。";
  if (!Number(form.travelDays) || Number(form.travelDays) < 1) return "请填写有效的出差天数。";
  return "";
}

function addLine(overrides = {}) {
  if (!confirmed.value) {
    formError.value = "请先确认申请信息，再新增费用明细。";
    return null;
  }
  const previous = tableDesktop.value ? form.items.at(-1) : null;
  const attribution = overrides.expenseAttribution ?? expenseOwnershipValue(previous);
  const inheritProject = attribution === "project" && previous?.expenseAttribution === "project";
  const item = createExpenseItem({
    cashSubject: tableDesktop.value ? form.cashSubject : "",
    matterGroupId: tableDesktop.value ? currentMatterGroup.value?.id || "" : "",
    expenseAttribution: attribution,
    accountingDepartment: null,
    projectId: inheritProject ? previous.projectId || "" : "",
    projectName: inheritProject ? previous.projectName || "" : "",
    projectBearers: inheritProject ? (previous.projectBearers || []).map(person => ({ ...person })) : [],
    ...overrides,
  });
  updateCategory(item);
  if (tableDesktop.value && attribution === "department") selectExpenseOwnership(item, attribution, defaultDepartmentBearer.value);
  form.items.push(item);
  let position = visibleExpenseItems.value.findIndex(entry => entry.index === form.items.length - 1);
  if (tableDesktop.value && position < 0) {
    resetDesktopExpenseFilters();
    expenseRecognitionFilter.value = "all";
    expenseDeductionFilter.value = "all";
    position = visibleExpenseItems.value.findIndex(entry => entry.index === form.items.length - 1);
  }
  setExpensePage(position < 0 ? expensePages.value : Math.floor(position / expensePageSize) + 1);
  return form.items[form.items.length - 1];
}

function addMileageLine() {
  addLine({ category: categoryOptions.value.includes("里程补贴") ? "里程补贴" : "自驾油费补贴", requiresInvoice: false, mileageRate: 0.45 });
}

function updateCategory(item, previousCategory = undefined) {
  fillExpenseAccountingSubject(item, accountingSubjectDefaults.value, previousCategory);
  const definition = categoryDefinitions.value.find((category) => category.name === item.category);
  item.requiresInvoice = definition?.requiresInvoice !== false;
  if (!item.requiresInvoice) {
    item.invoiceType = "";
    item.invoiceAmount = 0;
    item.amountWithoutTax = "";
    item.taxAmount = "";
    item.deductibleTax = 0;
    return;
  }
  item.invoiceType = invoiceTypeForCategory(item.category, item.invoiceType);
  Object.assign(item, mergeInvoiceBuyerDefault(item, form.company, { enabled: !tableDesktop.value }));
}

function removeLine(index) {
  form.items.splice(index, 1);
  if (index === expenseDetailIndex.value) expenseDetailIndex.value = -1;
  else if (index < expenseDetailIndex.value) expenseDetailIndex.value -= 1;
}

function requestRemoveLine(index) {
  if (index < 0 || !form.items[index]) return;
  removeExpenseIndex.value = index;
}

function cancelRemoveLine() {
  removeExpenseIndex.value = -1;
}

function confirmRemoveLine() {
  const index = removeExpenseIndex.value;
  removeExpenseIndex.value = -1;
  if (index >= 0) removeLine(index);
}

function openExpenseDetail(index) {
  if (tableDesktop.value && (saving.value || ocrBusy.value)) return;
  expenseDetailIndex.value = index;
}

function recalculateInlineItem(item) {
  if (!props.session?.invoiceTaxRulesVersion) return;
  const source = item.invoiceTaxMeta || ![RAIL_PAPER, RAIL_ELECTRONIC].includes(item.invoiceType)
    ? item : { ...item, invoiceTaxMeta: normalizeTaxMeta() };
  Object.assign(item, reconcileInvoiceTax(initializeAirConfirmations(source)));
}

function closeExpenseDetail() {
  expenseDetailIndex.value = -1;
}

function expenseRecognitionLabel(item) {
  return expenseRecognitionState(item).label;
}

function expenseRecognitionCode(item) {
  return expenseRecognitionState(item).value;
}

function expenseRecognitionClass(item) {
  return expenseRecognitionState(item).className;
}

// Keep ownership columns aligned and allow a name plus amount on one line.
const applicationOwnershipColumnWidth = 128;
const applicationDesktopColumns = computed(() => [
  ...(bulkActive.value ? [EXPENSE_SELECTION_COLUMN] : []),
  ...EXPENSE_FINANCE_COLUMNS.map(column => ["accountingDepartment", "accountingBearers"].includes(column.key)
    ? { ...column, width: applicationOwnershipColumnWidth }
    : column),
  ...EXPENSE_FILE_COLUMNS.map(column => column.key === "receipts"
    ? { ...column, required: form.cashSubject === "cash" }
    : column),
  { ...EXPENSE_DETAILS_COLUMN, label: "编辑" },
]);
const applicationTableWidth = computed(() => applicationDesktopColumns.value.reduce((total, column) => total + column.width, 0));
const applicationDepartmentWidth = computed(() => applicationDesktopColumns.value.find(column => column.key === "accountingDepartment").width);
const matterDialog = shallowRef(null);
const currentMatterGroup = computed(() => form.matterGroups.at(-1));
const ungroupedMatterItems = computed(() => form.items.filter(item => !item.matterGroupId));
function openMatterDialog(item = null) {
  if (!tableDesktop.value || !confirmed.value || ocrBusy.value || saving.value || form.matterGroups.length >= 50) return;
  matterDialog.value = { itemId: item?.id || "" };
}
function confirmMatterGroup(name) {
  if (!matterDialog.value || !tableDesktop.value || ocrBusy.value || saving.value || form.matterGroups.length >= 50) return;
  if (matterGroupNameError(name, form.matterGroups)) return;
  const itemId = matterDialog.value.itemId;
  const item = itemId && form.items.find(row => row.id === itemId);
  if (itemId && !item) return;
  const group = createExpenseMatterGroup(name, form.matterGroups);
  if (!group) return;
  const assignedItems = item ? [item] : ungroupedMatterItems.value;
  form.matterGroups.push(group);
  assignedItems.forEach(item => { item.matterGroupId = group.id; });
  statusMessage.value = `${assignedItems.length ? `已将 ${assignedItems.length} 条费用归入“${name}”，` : ''}之后新增费用默认归入“${name}”。`;
  matterDialog.value = null;
}
watch(tableDesktop, desktop => { if (!desktop) matterDialog.value = null; });

function resetDesktopExpenseFilters() {
  expenseMatterFilter.value = "";
  desktopCategoryFilter.value = "";
  accountingSubjectFilter.value = "";
}
const visibleExpenseItems = computed(() => {
  const rows = expenseRows.value.filter(({ item, deduction }) => {
    if (!tableDesktop.value && (expenseRecognitionFilter.value !== "all" && expenseRecognitionCode(item) !== expenseRecognitionFilter.value
      || expenseDeductionFilter.value !== "all" && deduction.statusCode !== expenseDeductionFilter.value)) return false;
    if (!tableDesktop.value) return expenseCategoryFilter.value === "all" || item.category === expenseCategoryFilter.value;
    return (!expenseMatterFilter.value || (item.matterGroupId || "unassigned") === expenseMatterFilter.value)
      && (!desktopCategoryFilter.value || expenseCategoryFilterKey(item.category) === desktopCategoryFilter.value)
      && (!accountingSubjectFilter.value || expenseAccountingSubjectFilterKey(effectiveAccountingSubject(item)) === accountingSubjectFilter.value);
  });
  return tableDesktop.value ? sortExpenseEntries(rows, expenseDateSort.value, form.matterGroups) : rows;
});
const { page: expensePage, pages: expensePages, rows: pagedExpenseItems, pageSize: expensePageSize, setPage: setExpensePage } = useExpensePagination(visibleExpenseItems, {
  resetSources: [expenseCategoryFilter, expenseRecognitionFilter, expenseDeductionFilter, expenseMatterFilter,
    desktopCategoryFilter, accountingSubjectFilter, expenseDateSort, currentDraftId, tableDesktop],
});
const applicationRows = computed(() => pagedExpenseItems.value.map(row => ({
  ...row, allocationGroups: tableDesktop.value ? expenseDepartmentAllocations(row.item, employees.value) : [],
})));
const bulk = useExpenseBulkSelection(computed(() => form.items), pagedExpenseItems, currentDraftId);
const { active: bulkActive, selected: bulkSelected, hiddenCount: bulkHiddenCount, allPageSelected: bulkAllPage, somePageSelected: bulkSomePage } = bulk;
const bulkDisabled = computed(() => !confirmed.value || !referencesReady.value || ocrBusy.value || saving.value);
function toggleBulk() {
  if (bulkDisabled.value || bulkField.value) return;
  if (bulkActive.value) bulk.finish(); else bulkActive.value = true;
}
function openBulkField(field) {
  if (bulkDisabled.value || !bulkSelected.value.length) return;
  bulkDialogDirty.value = false; bulkField.value = field;
}
function closeBulkField() { bulkField.value = ''; bulkDialogDirty.value = false; }
function applyBulkField(value) {
  if (bulkDisabled.value || !bulkField.value || !bulkSelected.value.length) return;
  if (bulkField.value === 'matterGroup' && value.newMatterGroup?.id === value.matterGroupId) form.matterGroups.push(value.newMatterGroup);
  const updates = bulkSelected.value.map(item => [item, applyExpenseBulkEdit(item, bulkField.value, value, defaultDepartmentBearer.value, accountingSubjectDefaults.value)]);
  updates.forEach(([item, next]) => Object.assign(item, next));
  statusMessage.value = `已应用到 ${updates.length} 条费用，请保存草稿或提交申报。`;
  closeBulkField();
}
function requestBulkDelete() {
  if (bulkDisabled.value || bulkField.value || !bulkSelected.value.length) return;
  bulkDeleteKeys.value = bulkSelected.value.map(expenseSelectionKey);
}
function confirmBulkDelete() {
  if (bulkDisabled.value || !bulkDeleteKeys.value) return;
  const keys = new Set(bulkDeleteKeys.value);
  let count = 0;
  for (let index = form.items.length - 1; index >= 0; index--) {
    if (keys.has(expenseSelectionKey(form.items[index]))) { removeLine(index); count++; }
  }
  bulkDeleteKeys.value = null;
  statusMessage.value = `已删除 ${count} 条费用，请保存草稿或提交申报。`;
}
watch(currentDraftId, () => { bulkDeleteKeys.value = null; });
watch(tableDesktop, desktop => { if (!desktop && !bulkField.value) bulk.finish(); });

function expenseAttachmentCount(item) {
  return ["receiptFiles", "routeFiles", "supplementFiles"].reduce((total, key) => total + (item[key]?.length || 0), 0);
}

function fileSummary(file) {
  return { name: file.name, size: file.size, type: file.type || "application/octet-stream", file };
}

async function selectFiles(files) {
  if (!tableDesktop.value) return selectMobileFiles(files);
  if (ocrBusy.value) return;
  if (!confirmed.value) {
    formError.value = "请先确认申请信息，再上传票据。";
    return;
  }
  clearMessages();
  duplicateReviewOpen.value = false;
  skippedImportProblems.value = [];
  const workbookFiles = files.filter(isExpenseWorkbook);
  const receiptFiles = files.filter(isInvoiceOcrFile);
  const unsupportedFiles = files.filter((file) => !isExpenseWorkbook(file) && !isInvoiceOcrFile(file));
  if (files.some(file => file.size > 20 * 1024 * 1024)) {
    formError.value = "单个文件不超过 20MB。";
    return;
  }
  importBusy.value = true;
  const generation = draftGeneration;
  const importIsCurrent = () => !disposed && generation === draftGeneration && confirmed.value;
  try {
  uploadProgress.value = receiptFiles.length ? { done: 0, total: receiptFiles.length } : null;
  const batch = await inspectInvoiceBatch(receiptFiles, recognizeInvoice, {
    isCurrent: importIsCurrent,
    onProgress: done => { uploadProgress.value = { done, total: receiptFiles.length }; },
  });
  uploadProgress.value = null;
  if (!batch || !importIsCurrent()) return;
  if (batch.error) {
    formError.value = batch.error;
    return;
  }
  let importedRows = 0;
  let recognizedFiles = 0;
  let partialFiles = 0;
  let failedFiles = 0;
  let skippedFiles = unsupportedFiles.length;
  let skippedRows = 0;
  let duplicateFiles = 0;
  let duplicateRows = 0;
  const fileLabel = file => file.webkitRelativePath || file.name;
  const duplicateReference = item => {
    const index = form.items.indexOf(item);
    return index >= 0 ? `第 ${index + 1} 条费用` : "本批另一份票据";
  };
  const problems = unsupportedFiles.map((file) => ({ file: fileLabel(file), message: "不支持的文件格式" }));
  const mergedInto = new Map();

  for (const file of workbookFiles) {
    const result = await parseExpenseWorkbook(file, { allowedCategories: categoryOptions.value });
    if (!importIsCurrent()) return;
    if (result.fatalError) {
      skippedFiles += 1;
      problems.push({ file: file.name, message: result.fatalError });
      continue;
    }
    result.rows.forEach((row) => {
      const imported = expenseItemFromWorkbookRow(row);
      imported.requiresInvoice = categoryDefinitions.value.find(category => category.name === imported.category)?.requiresInvoice !== false;
      const duplicateIndex = findInvoiceDuplicate(form.items, imported);
      if (duplicateIndex >= 0) {
        duplicateRows += 1;
        const existing = form.items[duplicateIndex];
        problems.push({ file: fileLabel(file), message: () => `第 ${row.rowNumber} 行与${duplicateReference(existing)}的发票号码相同，已跳过重复费用` });
        return;
      }
      const line = addLine(imported);
      // Preserve the actual template selection, including an unfilled invoice type.
      if (line?.requiresInvoice) line.invoiceType = imported.invoiceType;
      importedRows += 1;
    });
    skippedRows += result.errors.length;
    result.errors.forEach((error) => problems.push({ file: file.name, message: `第 ${error.rowNumber} 行：${error.message}` }));
  }

  const fingerprints = await receiptFingerprintIndex(form.items);
  if (!importIsCurrent()) return;
  for (const { entry: file, result, error } of batch.receipts) {
    const fingerprint = await receiptFingerprint(file);
    if (!importIsCurrent()) return;
    const duplicateIndex = findReceiptDuplicate(fingerprints, fingerprint, form.items);
    if (duplicateIndex >= 0) {
      duplicateFiles += 1;
      const existing = form.items[duplicateIndex];
      let matchedFile = null;
      for (const entry of existing.receiptFiles || []) {
        if (entry.available !== false && await receiptFingerprint(entry.file) === fingerprint) { matchedFile = entry; break; }
      }
      if (!importIsCurrent()) return;
      problems.push({ file: fileLabel(file), incoming: { ...fileSummary(file), path: fileLabel(file) }, retainedItem: existing, matchedFile, basis: "content", message: () => `文件内容与${duplicateReference(existing)}的原始票据相同，已跳过` });
      continue;
    }
    const line = addLine({
      category: "",
      description: file.name.replace(/\.[^.]+$/, "") || "上传票据",
      date: "",
      amount: "",
      invoiceAmount: "",
      amountWithoutTax: "",
      taxAmount: "",
      invoiceNo: "",
      receiptFiles: [fileSummary(file)],
      recognized: false,
    });
    if (!line) return;
    rememberReceiptFingerprint(fingerprints, fingerprint, line);
    if (error) {
      line.recognitionStatus = "failed";
      line.recognitionMessage = error;
      failedFiles += 1;
      continue;
    }
    try {
      const previousAmount = line.amount;
      const previousCategory = line.category;
      Object.assign(line, mergeInvoiceRecognition(line, result, { allowedCategories: categoryOptions.value, defaultExpenseDate: tableDesktop.value, invoiceTaxRules: tableDesktop.value && props.session?.invoiceTaxRulesVersion >= 1 }));
      if (tableDesktop.value) syncFullExpenseBearer(line, previousAmount);
      updateCategory(line, previousCategory);
      const duplicateIndex = findInvoiceDuplicate(form.items, line);
      if (duplicateIndex >= 0) {
        const existing = form.items[duplicateIndex];
        const needsReceipt = !(existing.receiptFiles || []).some(entry => entry.available !== false);
        if (needsReceipt) existing.receiptFiles = [fileSummary(file)];
        rememberReceiptFingerprint(fingerprints, fingerprint, existing);
        mergedInto.set(line, existing);
        duplicateFiles += 1;
        problems.push({ file: fileLabel(file), incoming: { ...fileSummary(file), path: fileLabel(file) }, incomingFields: { ...line }, retainedItem: existing, basis: "invoice", action: needsReceipt ? "attached" : "skipped", message: () => `发票号码 ${line.invoiceNo} 与${duplicateReference(existing)}相同，${needsReceipt ? '原始票据已补到该条费用，未重复新增费用' : '已跳过重复费用'}` });
        removeLine(form.items.indexOf(line));
        continue;
      }
      if (line.recognitionStatus === "recognized") recognizedFiles += 1;
      else if (line.recognitionStatus === "failed") failedFiles += 1;
      else partialFiles += 1;
    } catch (error) {
      if (!importIsCurrent()) return;
      if (!form.items.includes(line)) continue;
      line.recognitionStatus = "failed";
      line.recognitionMessage = error instanceof Error ? error.message : "票据识别失败，请手工填写";
      failedFiles += 1;
    }
  }

  if (!importIsCurrent()) return;
  const notice = expenseImportNotice({ importedRows, recognizedFiles, partialFiles, failedFiles, skippedFiles, skippedRows, duplicateFiles, duplicateRows });
  skippedImportProblems.value = problems.map(problem => ({ file: problem.file, message: typeof problem.message === "function" ? problem.message() : problem.message, review: problem.incoming ? duplicateReviewEvidence(problem, form.items, mergedInto) : null }));
  const noticeMessage = tableDesktop.value ? notice.message.replace("详见未导入原因", "可查看原件对比") : notice.message;
  if (notice.warning) formError.value = noticeMessage;
  else statusMessage.value = noticeMessage;
  } finally { importBusy.value = false; uploadProgress.value = null; }
}

async function selectMobileFiles(files) {
  if (ocrBusy.value) return;
  if (!confirmed.value) {
    formError.value = "请先确认申请信息，再上传票据。";
    return;
  }
  clearMessages();
  duplicateReviewOpen.value = false;
  skippedImportProblems.value = [];
  const workbookFiles = files.filter(isExpenseWorkbook);
  const receiptFiles = files.filter(isInvoiceOcrFile);
  const unsupportedFiles = files.filter((file) => !isExpenseWorkbook(file) && !isInvoiceOcrFile(file));
  if (files.some(file => file.size > 20 * 1024 * 1024)) {
    formError.value = "单个文件不超过 20MB。";
    return;
  }
  importBusy.value = true;
  const generation = draftGeneration;
  const importIsCurrent = () => !disposed && generation === draftGeneration && confirmed.value;
  try {
  let importedRows = 0;
  let recognizedFiles = 0;
  let partialFiles = 0;
  let failedFiles = 0;
  let skippedFiles = unsupportedFiles.length;
  let skippedRows = 0;
  let duplicateFiles = 0;
  let duplicateRows = 0;
  const fileLabel = file => file.webkitRelativePath || file.name;
  const duplicateReference = item => {
    const index = form.items.indexOf(item);
    return index >= 0 ? `第 ${index + 1} 条费用` : "本批另一份票据";
  };
  const problems = unsupportedFiles.map((file) => ({ file: fileLabel(file), message: "不支持的文件格式" }));
  const mergedInto = new Map();

  for (const file of workbookFiles) {
    const result = await parseExpenseWorkbook(file, { allowedCategories: categoryOptions.value });
    if (!importIsCurrent()) return;
    if (result.fatalError) {
      skippedFiles += 1;
      problems.push({ file: file.name, message: result.fatalError });
      continue;
    }
    result.rows.forEach((row) => {
      const imported = expenseItemFromWorkbookRow(row);
      imported.requiresInvoice = categoryDefinitions.value.find(category => category.name === imported.category)?.requiresInvoice !== false;
      const duplicateIndex = findInvoiceDuplicate(form.items, imported);
      if (duplicateIndex >= 0) {
        duplicateRows += 1;
        const existing = form.items[duplicateIndex];
        problems.push({ file: fileLabel(file), message: () => `第 ${row.rowNumber} 行与${duplicateReference(existing)}的发票号码相同，已跳过重复费用` });
        return;
      }
      const line = addLine(imported);
      // Preserve the actual template selection, including an unfilled invoice type.
      if (line?.requiresInvoice) line.invoiceType = imported.invoiceType;
      importedRows += 1;
    });
    skippedRows += result.errors.length;
    result.errors.forEach((error) => problems.push({ file: file.name, message: `第 ${error.rowNumber} 行：${error.message}` }));
  }

  stopUploadQueue = false;
  uploadProgress.value = receiptFiles.length ? { done: 0, total: receiptFiles.length } : null;
  const fingerprints = await receiptFingerprintIndex(form.items);
  if (!importIsCurrent()) return;
  const receiptQueue = [];
  let processedFiles = 0;
  for (const file of receiptFiles) {
    const fingerprint = await receiptFingerprint(file);
    if (!importIsCurrent()) return;
    const duplicateIndex = findReceiptDuplicate(fingerprints, fingerprint, form.items);
    if (duplicateIndex >= 0) {
      duplicateFiles += 1;
      const existing = form.items[duplicateIndex];
      let matchedFile = null;
      for (const entry of existing.receiptFiles || []) {
        if (entry.available !== false && await receiptFingerprint(entry.file) === fingerprint) { matchedFile = entry; break; }
      }
      if (!importIsCurrent()) return;
      problems.push({ file: fileLabel(file), incoming: { ...fileSummary(file), path: fileLabel(file) }, retainedItem: existing, matchedFile, basis: "content", message: () => `文件内容与${duplicateReference(existing)}的原始票据相同，已跳过` });
      uploadProgress.value = { done: ++processedFiles, total: receiptFiles.length };
      continue;
    }
    const line = addLine({
      category: "",
      description: file.name.replace(/\.[^.]+$/, "") || "上传票据",
      date: "",
      amount: "",
      invoiceAmount: "",
      amountWithoutTax: "",
      taxAmount: "",
      invoiceNo: "",
      receiptFiles: [fileSummary(file)],
      recognized: false,
      recognitionStatus: "queued",
      recognitionMessage: "等待识别",
    });
    if (!line) return;
    rememberReceiptFingerprint(fingerprints, fingerprint, line);
    receiptQueue.push({ file, line, fingerprint });
  }
  for (const { file, line, fingerprint } of receiptQueue) {
    if (stopUploadQueue || !importIsCurrent()) break;
    if (!form.items.includes(line)) {
      uploadProgress.value = { done: ++processedFiles, total: receiptFiles.length };
      continue;
    }
    line.recognitionStatus = "recognizing";
    line.recognitionMessage = "正在进行本地 OCR 识别";
    try {
      const result = await recognizeInvoice(file);
      if (!importIsCurrent()) return;
      if (!form.items.includes(line)) continue;
      const previousAmount = line.amount;
      const previousCategory = line.category;
      Object.assign(line, mergeInvoiceRecognition(line, result, { allowedCategories: categoryOptions.value, defaultExpenseDate: tableDesktop.value, invoiceTaxRules: tableDesktop.value && props.session?.invoiceTaxRulesVersion >= 1 }));
      if (tableDesktop.value) syncFullExpenseBearer(line, previousAmount);
      updateCategory(line, previousCategory);
      const duplicateIndex = findInvoiceDuplicate(form.items, line);
      if (duplicateIndex >= 0) {
        const existing = form.items[duplicateIndex];
        const needsReceipt = !(existing.receiptFiles || []).some(entry => entry.available !== false);
        if (needsReceipt) existing.receiptFiles = [fileSummary(file)];
        rememberReceiptFingerprint(fingerprints, fingerprint, existing);
        mergedInto.set(line, existing);
        duplicateFiles += 1;
        problems.push({ file: fileLabel(file), incoming: { ...fileSummary(file), path: fileLabel(file) }, incomingFields: { ...line }, retainedItem: existing, basis: "invoice", action: needsReceipt ? "attached" : "skipped", message: () => `发票号码 ${line.invoiceNo} 与${duplicateReference(existing)}相同，${needsReceipt ? '原始票据已补到该条费用，未重复新增费用' : '已跳过重复费用'}` });
        removeLine(form.items.indexOf(line));
        continue;
      }
      if (line.recognitionStatus === "recognized") recognizedFiles += 1;
      else if (line.recognitionStatus === "failed") failedFiles += 1;
      else partialFiles += 1;
    } catch (error) {
      if (!importIsCurrent()) return;
      if (!form.items.includes(line)) continue;
      line.recognitionStatus = "failed";
      line.recognitionMessage = error instanceof Error ? error.message : "票据识别失败，请手工填写";
      failedFiles += 1;
    } finally {
      if (importIsCurrent()) uploadProgress.value = { done: ++processedFiles, total: receiptFiles.length };
    }
  }
  uploadProgress.value = null;

  if (!importIsCurrent()) return;
  const notice = expenseImportNotice({ importedRows, recognizedFiles, partialFiles, failedFiles, skippedFiles, skippedRows, duplicateFiles, duplicateRows });
  skippedImportProblems.value = problems.map(problem => ({ file: problem.file, message: typeof problem.message === "function" ? problem.message() : problem.message, review: problem.incoming ? duplicateReviewEvidence(problem, form.items, mergedInto) : null }));
  const noticeMessage = tableDesktop.value ? notice.message.replace("详见未导入原因", "可查看原件对比") : notice.message;
  if (notice.warning) formError.value = noticeMessage;
  else statusMessage.value = noticeMessage;
  } finally { importBusy.value = false; uploadProgress.value = null; }
}

async function downloadTemplate() {
  clearMessages();
  if (!referencesReady.value) {
    formError.value = "系统配置尚未加载完成，请稍后重试";
    return;
  }
  try {
    await downloadExpenseTemplate({ allowedCategories: categoryOptions.value });
    statusMessage.value = "票据导入模板已下载";
  } catch (error) {
    formError.value = error instanceof Error ? error.message : "模板生成失败";
  }
}

function previewProof({ item, file = null }) {
  const files = [...(item.receiptFiles || []), ...(item.routeFiles || []), ...(item.supplementFiles || [])];
  previewFiles.value = { title: `${item.category}凭证`, files, selectedFile: file };
}


async function validateExpenseReceiptUpload(additions, existing) {
  if (additions.some(file => file.size > 20 * 1024 * 1024)) return "单个文件不超过 20MB。";
  const receipts = [...existing, ...additions].filter(entry => entry.available !== false && isInvoiceOcrFile(entry));
  if (receipts.length <= 1) return "";
  const item = selectedExpenseItem.value;
  if (!item || ocrBusy.value || saving.value) return "请等待当前操作完成后重新上传。";
  const generation = draftGeneration;
  const isCurrent = () => !disposed && generation === draftGeneration && selectedExpenseItem.value === item;
  importBusy.value = true;
  try {
    const batch = await inspectInvoiceBatch(receipts, async entry => recognizeInvoice(await readInvoiceReceipt(entry)), { isCurrent });
    return batch?.error ?? "费用已变化，请重新上传票据。";
  } finally {
    importBusy.value = false;
  }
}

async function recognizeExpenseReceipt(entry) {
  const selected = selectedExpenseItem.value;
  if (!selected || !entry || !isInvoiceOcrFile(entry) || entry.available === false || saving.value || ocrBusy.value) return;
  const id = selected.stableId || selected.id;
  const generation = draftGeneration;
  const previousStatus = selected.recognitionStatus;
  const currentItem = () => !disposed && generation === draftGeneration
    ? form.items.find(row => (row.stableId || row.id) === id) : null;
  const hasReceipt = row => row?.receiptFiles?.some(file => file === entry || (entry.id && file.id === entry.id) || (entry.file && file.file === entry.file));
  if (!hasReceipt(selected)) return;
  importBusy.value = true;
  selected.recognitionStatus = "recognizing";
  selected.recognitionMessage = "正在识别原始票据";
  try {
    const result = await recognizeInvoice(await readInvoiceReceipt(entry));
    const current = currentItem();
    if (!current) return;
    if (!hasReceipt(current) || current.requiresInvoice === false) {
      current.recognitionStatus = previousStatus;
      current.recognitionMessage = "票据或费用类型已变化，本次识别结果未应用";
      return;
    }
    Object.assign(current, mergeReplacementInvoice(current, result, form.items, {
      allowedCategories: categoryOptions.value, defaultExpenseDate: true, invoiceTaxRules: props.session?.invoiceTaxRulesVersion >= 1,
    }));
  } catch (error) {
    const current = currentItem();
    if (current) {
      current.recognitionStatus = "failed";
      current.recognitionMessage = error instanceof Error ? error.message : "识别失败，请重新识别或更换清晰的原始票据";
    }
  } finally {
    if (!disposed && generation === draftGeneration) importBusy.value = false;
  }
}

function taxRulesCompatibilityError(submitting = false) {
  if (submitting && tableDesktop.value) {
    const invoiceError = cashInvoiceCompatibilityError(form.items, props.session?.expenseCashInvoiceVersion);
    if (invoiceError) return invoiceError;
  }
  const amountsError = applicationAmountsCompatibilityError(form.items, props.claim?.items || [], props.session?.expenseAccountingAmountsVersion)
    || (submitting ? applicationAmountsError(form.items, form.company) : "");
  if (amountsError) return amountsError;
  const departmentError = accountingDepartmentCompatibilityError(form.items, props.claim?.items, props.session?.expenseAccountingDepartmentVersion);
  if (departmentError) return departmentError;
  if (!(props.session?.expenseCashSubjectVersion >= 1) && (form.cashSubject || form.items.some(item => item.cashSubject))) {
    return "现金科目需更新后端后才能保存，已选内容会保留在当前页面。";
  }
  if (form.cashSubject && !form.items.length) return "请先新增一条费用明细，再保存所选现金科目。";
  if (!(props.session?.expenseAccountingSubjectVersion >= 1)
    && form.items.some(item => item.accountingSubject)) {
    return "财务核算科目需更新后端后才能保存，已选内容会保留在当前页面。";
  }
  if (props.session?.expenseAccountingSubjectVersion === 1
    && form.items.some(item => {
      const fallback = automaticAccountingSubject(item.category);
      return fallback && item.accountingSubject && item.accountingSubject !== fallback;
    })) {
    return "当前后端不支持修改自动带出的财务核算科目，已选科目会保留在当前页面。";
  }
  const matterError = matterGroupsCompatibilityError(form, props.session?.expenseMatterGroupsVersion);
  if (matterError) return matterError;
  if (submitting && tableDesktop.value && !form.recipients.length) return "请选择一位收款人。";
  if (form.recipients.length > 1 && !(props.session?.expenseRecipientsVersion >= 1)) return "请重新选择一位收款人后再保存。";
  const otherTaxError = otherTaxCompatibilityError(form.items, props.session?.invoiceTaxRulesVersion);
  if (otherTaxError) return otherTaxError;
  const travelTaxError = travelTaxRulesCompatibilityError(form.items, props.session?.invoiceTaxRulesVersion);
  if (travelTaxError) return travelTaxError;
  const attributionError = expenseAttributionCompatibilityError(form.items, props.claim?.items, props.session?.expenseAttributionVersion);
  if (attributionError) return attributionError;
  if (!(props.session?.invoiceTaxRulesVersion >= 2) && form.items.some(item => [item.invoiceTaxMeta?.taxSource, item.invoiceTaxMeta?.netSource].includes("rail_electronic_formula"))) {
    return "铁路电子客票自动计算目前仅供预览，正式发布后即可保存；如需立即保存，请按票面手工填写税额和不含税金额。";
  }
  return !(props.session?.invoiceTaxRulesVersion >= 1) && form.items.some(item => item.invoiceType === "铁路纸质客票" || item.invoiceTaxMeta)
    ? "铁路客票新规则尚未启用，暂不能保存此类调整，请稍后刷新。" : "";
}

function validateForSubmit() {
  const baseError = validateBaseInfo();
  if (baseError) return baseError;
  const dateError = dateRangeCompatibilityError();
  if (dateError) return dateError;
  const taxRulesError = taxRulesCompatibilityError(true);
  if (taxRulesError) return taxRulesError;
  if (!confirmed.value) return "请先确认申请信息。";
  if (!form.items.length) return "请至少添加一条费用明细。";
  const duplicate = duplicateInvoicePair(form.items);
  if (duplicate) return `第 ${duplicate[1] + 1} 条与第 ${duplicate[0] + 1} 条费用的发票号码相同，请移除重复费用。`;
  for (const [index, item] of form.items.entries()) {
    if (tableDesktop.value ? expenseCategoryNeedsSelection(item.category) : !String(item.category || "").trim()) {
      openExpenseDetail(index);
      return `请选择第 ${index + 1} 条费用的费用类型。`;
    }
    if (!String(item.description || "").trim()) {
      openExpenseDetail(index);
      return `请填写第 ${index + 1} 条费用的费用说明。`;
    }
    if (!item.date) {
      if (tableDesktop.value) openExpenseDetail(index);
      return `请填写第 ${index + 1} 条费用的费用发生日期。`;
    }
    if (!Number(item.amount) || Number(item.amount) <= 0) {
      if (tableDesktop.value) openExpenseDetail(index);
      return `请填写第 ${index + 1} 条费用大于 0 的报销金额。`;
    }
    const ownershipError = expenseOwnershipError(item, index + 1);
    if (ownershipError) {
      openExpenseDetail(index);
      return ownershipError;
    }
    if ((tableDesktop.value ? invoiceReceiptRequired(item) : item.requiresInvoice) && !item.receiptFiles?.some(file => file.available !== false)) {
      if (tableDesktop.value) openExpenseDetail(index);
      return `请上传第 ${index + 1} 条费用的原始票据。`;
    }
    if (tableDesktop.value && !invoiceDetailsRequired(item)) continue;
    if (item.requiresInvoice && !String(item.invoiceNo || "").trim()) {
      if (tableDesktop.value) { openExpenseDetail(index); return `请在第 ${index + 1} 条费用的发票信息中识别原票，取得发票号码。`; }
      return `请填写第 ${index + 1} 条费用的发票号码。`;
    }
    if (item.requiresInvoice && !item.invoiceType) return `请选择第 ${index + 1} 条费用的票种。`;
    if (item.requiresInvoice && !Number(item.invoiceAmount ?? item.amount)) {
      if (tableDesktop.value) { openExpenseDetail(index); return `请在第 ${index + 1} 条费用的发票信息中识别原票，取得发票价税合计。`; }
      return `请填写第 ${index + 1} 条费用的发票价税合计。`;
    }
    if (item.invoiceType === "增值税专用发票" && !String(item.buyerName || "").trim()) return `请填写第 ${index + 1} 条增值税专票的购买方名称。`;
    if (tableDesktop.value) {
      const buyerCheck = invoiceBuyerCheck(item, form.company);
      if (buyerCheck.error) { openExpenseDetail(index); return `第 ${index + 1} 条费用：${buyerCheck.message}`; }
    }
    const taxPreview = evaluateInvoiceDeduction(item, { company: form.company });
    if (taxPreview.submissionError) return `第 ${index + 1} 条费用：${taxPreview.submissionError}。`;
    if (taxPreview.taxAmount !== null && taxPreview.taxAmount > taxPreview.invoiceAmount) return `第 ${index + 1} 条费用的税额不能大于价税合计。`;
    if (taxPreview.amountWithoutTax !== null && taxPreview.amountWithoutTax > taxPreview.invoiceAmount) return `第 ${index + 1} 条费用的未税金额不能大于价税合计。`;
    const taxDifference = Math.abs(taxPreview.amountWithoutTax + taxPreview.taxAmount - taxPreview.invoiceAmount);
    if (item.requiresInvoice && taxPreview.taxAmount !== null && taxPreview.amountWithoutTax !== null && taxDifference > 0.05) return `第 ${index + 1} 条费用的未税金额与税额之和应等于发票价税合计。`;
  }
  return "";
}

function payload() {
  return {
    id: currentDraftId.value,
    revision: claimRevision.value,
    ...form,
    cashSubject: tableDesktop.value && props.session?.expenseCashSubjectVersion >= 1 ? form.cashSubject : undefined,
    expenseStartDate: tableDesktop.value && props.session?.expenseDateRangeVersion >= 1 || form.expenseStartDate ? form.expenseStartDate : undefined,
    expenseEndDate: tableDesktop.value && props.session?.expenseDateRangeVersion >= 1 || form.expenseEndDate ? form.expenseEndDate : undefined,
    travelDays: form.expenseStartDate || form.expenseEndDate ? rangeDays.value ?? 0 : form.travelDays,
    recipients: tableDesktop.value || Array.isArray(props.claim?.recipients) ? form.recipients.map(item => ({ ...item })) : undefined,
    applicant: applicantName.value,
    items: form.items.map((item) => ({
      ...item,
      cashSubject: props.session?.expenseCashSubjectVersion >= 1
        ? (replaceCashSubject.value || form.cashSubject ? form.cashSubject : item.cashSubject)
        : undefined,
      accountingSubject: props.session?.expenseAccountingSubjectVersion >= 1
        ? item.accountingSubject || ""
        : undefined,
    })),
  };
}

function saveDraft() {
  clearMessages();
  if (!(props.session?.expenseDraftValidationVersion >= 2)) {
    formError.value = "草稿独立保存需发布配套后端后使用，当前修改已保留。"; return;
  }
  formError.value = expenseCategoryEditCompatibilityError(form.items, props.session?.expenseCategoryEditVersion) || expenseAmountCompatibilityError(form.items, props.session?.expenseCategoryAmountVersion) || expenseCategoryCompatibilityError(form.items, serverCategoryDefinitions.value, serverCategoryCatalogVersion.value) || dateRangeCompatibilityError() || taxRulesCompatibilityError();
  if (formError.value) return;
  if (ocrBusy.value) {
    formError.value = "票据正在识别，请稍后保存。";
    return;
  }
  if (saving.value) return;
  saving.value = true;
  const generation = draftGeneration;
  emit("save", payload(), async (result) => {
    if (disposed || generation !== draftGeneration) return;
    saving.value = false;
    if (!result?.ok) {
      formError.value = result?.error || "草稿保存失败";
      return;
    }
    currentDraftId.value = result.item?.id || currentDraftId.value;
    claimRevision.value = result.item?.revision;
    await markClean();
  });
}

function submitClaim() {
  clearMessages();
  if (ocrBusy.value) {
    formError.value = "票据正在识别，请稍后提交。";
    return;
  }
  showRequiredErrors.value = true;
  datesRequired.value = true;
  formError.value = expenseCategoryEditCompatibilityError(form.items, props.session?.expenseCategoryEditVersion) || expenseAmountCompatibilityError(form.items, props.session?.expenseCategoryAmountVersion) || expenseCategoryCompatibilityError(form.items, serverCategoryDefinitions.value, serverCategoryCatalogVersion.value) || validateForSubmit();
  if (formError.value || saving.value) return;
  saving.value = true;
  const generation = draftGeneration;
  emit("submit", payload(), async (result) => {
    if (disposed || generation !== draftGeneration) return;
    saving.value = false;
    if (!result?.ok) {
      formError.value = result?.error || "报销单提交失败";
      return;
    }
    await resetForm();
  });
}

async function markClean() {
  await nextTick();
  cleanSnapshot = serializeForm();
  emit("dirty-change", false);
}

async function resetForm() {
  matterDialog.value = null;
  replaceCashSubject.value = false;
  draftGeneration += 1;
  datesRequired.value = false;
  showRequiredErrors.value = false;
  Object.assign(form, createInitialForm());
  form.items.splice(0);
  if (referencesReady.value) companySelection.value = companyOptions.value[0]?.value || "";
  applyApplicantExpenseDefaults(applicantEmployee.value);
  confirmed.value = false;
  claimRevision.value = undefined;
  currentDraftId.value = `draft-${Date.now()}-${Math.random().toString(16).slice(2)}`;
  expenseDetailIndex.value = -1;
  removeExpenseIndex.value = -1;
  previewFiles.value = null;
  resetDesktopExpenseFilters();
  expenseDateSort.value = "none";
  expenseCategoryFilter.value = "all";
  expenseRecognitionFilter.value = "all";
  expenseDeductionFilter.value = "all";
  clearMessages();
  skippedImportProblems.value = [];
  duplicateReviewOpen.value = false;
  await markClean();
}

watch(() => [props.session?.name, props.session?.userId], () => {
  if (!form.applicant || form.applicant === "当前用户") form.applicant = applicantName.value;
  if (!tableDesktop.value && (!form.bearer || form.bearer === "当前用户")) form.bearer = applicantName.value;
  if (!form.recipient || form.recipient === "当前用户") form.recipient = applicantName.value;
  if (!props.claim && form.recipients.length === 1 && !form.recipients[0].id) {
    form.recipients = [{ id: String(props.session?.userId || ""), name: applicantName.value }];
    form.recipientId = form.recipients[0].id;
  }
});
watch(() => form.company, (company) => {
  form.items.forEach((item) => Object.assign(item, mergeInvoiceBuyerDefault(item, company, { enabled: !tableDesktop.value })));
});
watch(accountingSubjectFilterOptions, (options) => {
  if (accountingSubjectFilter.value && !options.some(option => option.value === accountingSubjectFilter.value)) accountingSubjectFilter.value = "";
});
watch(recognitionFilterOptions, (options) => {
  if (!options.some((option) => option.value === expenseRecognitionFilter.value)) expenseRecognitionFilter.value = "all";
});
watch(deductionFilterOptions, (options) => {
  if (!options.some((option) => option.value === expenseDeductionFilter.value)) expenseDeductionFilter.value = "all";
});
function updateExpenseHeading() {
  const heading = expenseTableHeading.value;
  if (!tableDesktop.value || !heading) { expenseHeadingOffset.value = 0; return; }
  // Follow the stacked form viewport while respecting the table clipping frame.
  const headingBox = heading.getBoundingClientRect();
  const normalTop = headingBox.top - expenseHeadingOffset.value;
  let visibleTop = 0;
  for (let ancestor = heading.parentElement; ancestor; ancestor = ancestor.parentElement) {
    if (["auto", "scroll", "hidden", "clip"].includes(getComputedStyle(ancestor).overflowY)) {
      visibleTop = Math.max(visibleTop, ancestor.getBoundingClientRect().top + ancestor.clientTop);
    }
  }
  const tableBottom = heading.closest("table").getBoundingClientRect().bottom;
  expenseHeadingOffset.value = Math.max(0, Math.min(visibleTop - normalTop, tableBottom - headingBox.height - normalTop));
}

watch([expenseTableViewport, expenseTableScrollbar], ([viewport, scrollbar], _previous, onCleanup) => {
  if (!viewport || !scrollbar) return;
  const scrollSync = createHorizontalScrollSync(viewport, scrollbar);
  let headingFrame = null;
  const scheduleHeading = () => {
    if (headingFrame !== null) return;
    headingFrame = requestAnimationFrame(() => { headingFrame = null; updateExpenseHeading(); });
  };
  window.addEventListener("scroll", scheduleHeading, { capture: true, passive: true });
  window.addEventListener("resize", scheduleHeading);
  const updateScrollbar = () => {
    // Match the scroll range even when the content area has a vertical scrollbar.
    const width = `${viewport.scrollWidth + scrollbar.clientWidth - viewport.clientWidth}px`;
    if (scrollbar.firstElementChild.style.width !== width) scrollbar.firstElementChild.style.width = width;
    scrollSync.refresh();
    scheduleHeading();
  };
  const observer = new ResizeObserver(updateScrollbar);
  observer.observe(viewport);
  observer.observe(viewport.firstElementChild);
  observer.observe(scrollbar);
  updateScrollbar();
  onCleanup(() => {
    observer.disconnect();
    scrollSync.dispose();
    window.removeEventListener("scroll", scheduleHeading, true);
    window.removeEventListener("resize", scheduleHeading);
    if (headingFrame !== null) cancelAnimationFrame(headingFrame);
    expenseHeadingOffset.value = 0;
  });
}, { flush: "post" });
watch(() => props.resetKey, () => resetForm());
watch(() => props.claim?.updatedAt, () => loadClaim(props.claim), { immediate: true });
watch([() => serializeForm(), bulkDialogDirty, ownershipDialogDirty], ([snapshot, bulkDirty, ownershipDirty]) => emit("dirty-change", snapshot !== cleanSnapshot || bulkDirty || ownershipDirty));
watch(() => saving.value || ocrBusy.value, (busy) => emit("busy-change", busy), { flush: "sync" });
watch([formError, statusMessage], ([error, status]) => {
  if (noticeTimer) window.clearTimeout(noticeTimer);
  noticeTimer = null;
  if (!error && !status) return;
  noticeTimer = window.setTimeout(clearMessages, 4500);
});
onMounted(() => {
  tableDesktopMedia = window.matchMedia("(min-width: 768px)");
  updateTableDesktop();
  tableDesktopMedia.addEventListener("change", updateTableDesktop);
  void loadReferenceData();
});
onBeforeUnmount(() => {
  tableDesktopMedia?.removeEventListener("change", updateTableDesktop);
  disposed = true;
  draftGeneration += 1;
  if (noticeTimer) window.clearTimeout(noticeTimer);
  emit("dirty-change", false);
  emit("busy-change", false);
});
</script>

<template>
  <div class="expense-page expense-application-page flex min-h-0 flex-1 flex-col gap-3">
    <div class="expense-application-layout min-h-0 flex-1" :class="{ 'expense-basic-only': !confirmed }" :inert="saving || Boolean(bulkField || bulkDeleteKeys) || (tableDesktop && duplicateReviewOpen)">
      <section id="expense-basic-info" class="expense-panel expense-application-pane flex min-h-0 flex-col overflow-hidden" aria-label="报销基础信息">
        <div class="expense-pane-content expense-basic-content flex min-h-0 flex-1 flex-col">
        <header class="expense-panel-header expense-basic-header">
          <span class="expense-step-number">01</span>
          <div class="expense-basic-heading"><h1 class="text-base font-bold text-slate-900">报销基础信息</h1><p class="mt-0.5 text-xs text-slate-400">{{ tableDesktop ? '带 * 字段为提交审批必填项' : '确认申请信息后可上传票据' }}</p></div>
          <button v-if="tableDesktop && confirmed" type="button" class="expense-button-success ml-auto shrink-0" disabled><CircleCheck class="h-4 w-4" />申请信息已确认</button>
        </header>
        <div class="expense-base-fields expense-basic-layout min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
          <div v-if="tableDesktop && returnedNotice" class="min-w-0 basis-full rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800" role="status" aria-label="退回意见">
            <strong>退回待修改{{ claim.returnFromNode ? ` · ${claim.returnFromNode}` : '' }}</strong>
            <p class="mt-1 whitespace-pre-wrap break-words">{{ returnedNotice.message }}</p>
          </div>
          <div v-if="!tableDesktop" class="expense-application-confirmation flex items-start justify-between gap-3"><div><h2 class="text-sm font-bold text-slate-800">申请信息</h2><p class="mt-1 text-xs text-slate-400">带 * 字段为提交审批必填项</p></div><button type="button" class="shrink-0" :class="confirmed ? 'expense-button-success' : 'expense-button-primary'" :disabled="confirmed" @click="setConfirmed"><CircleCheck class="h-4 w-4" />{{ confirmed ? "申请信息已确认" : "确认申请信息，开始上传" }}</button></div>
          <label class="expense-field expense-field-reason expense-base-text"><span><i>*</i> 报销事由</span><textarea v-model.trim="form.reason" maxlength="80" :rows="tableDesktop ? 1 : 3" class="expense-input min-h-[76px] resize-none py-2" placeholder="例如：上海客户拜访差旅报销" /><small class="text-right">{{ form.reason.length }} / 80</small></label>
          <label v-if="tableDesktop" class="expense-field expense-field-cash-subject">
            <span><i>*</i> 现金科目</span>
            <ExpenseSelect v-model="form.cashSubject" :options="CASH_SUBJECT_OPTIONS" placeholder="请选择现金科目" aria-label="现金科目" :invalid="Boolean(cashSubjectValidation)" described-by="expense-cash-subject-hint" @change="replaceCashSubject = true" />
            <small id="expense-cash-subject-hint" :class="cashSubjectValidation ? 'text-rose-600' : 'sr-only'" :role="cashSubjectValidation ? 'alert' : undefined">{{ cashSubjectValidation || '必填，请选择现金或CMB。' }}</small>
          </label>
          <label class="expense-field expense-field-company"><span><i v-if="companyRequired">*</i> 公司抬头</span><ExpenseSelect v-model="companySelection" :disabled="!referencesReady" :options="companyOptions" aria-label="公司抬头" :min-menu-width="300" /></label>
          <div class="expense-base-pair grid grid-cols-2 gap-3"><label class="expense-field expense-field-department"><span>所在部门</span><input v-model="form.department" :title="form.department" class="expense-input bg-slate-50" placeholder="未分配部门" disabled /></label><label class="expense-field expense-field-applicant"><span>申报人</span><input :value="applicantName" :title="applicantName" class="expense-input bg-slate-50" disabled /></label></div>
          <label v-if="tableDesktop" class="expense-field expense-field-recipient"><span><i>*</i> 收款人</span><ExpenseEmployeePicker v-model="recipientSelection" wrap-label :employees="employees" :selected-label="recipientLabel" label="收款人" description="默认申请人本人。选择其他员工后，将替换原收款人。" :disabled="!referencesReady" /></label>
          <div v-if="!tableDesktop" class="expense-base-pair grid grid-cols-2 gap-3">
            <label class="expense-field expense-field-bearer"><span><i>*</i> 费用承担人</span><ExpenseEmployeePicker v-model="bearerEmployeeId" :employees="employees" :selected-label="bearerLabel" :disabled="!referencesReady" /></label>
            <label class="expense-field expense-field-bearer-department"><span><i>*</i> 承担部门</span><ExpenseSelect v-model="departmentSelection" :disabled="!referencesReady" :options="departmentOptions" aria-label="承担部门" :min-menu-width="220" /></label>
          </div>
          <div v-if="tableDesktop" class="expense-date-range flex flex-wrap items-start gap-3" role="group" aria-label="费用日期范围">
            <label class="expense-field expense-field-range-date"><span><i>*</i> 费用开始日期</span><input :value="form.expenseStartDate" type="date" class="expense-input" aria-required="true" :aria-invalid="Boolean(rangeError)" :aria-describedby="rangeHint ? 'expense-range-hint' : undefined" @input="changeExpenseDate('expenseStartDate', $event.target.value)" /></label>
            <label class="expense-field expense-field-range-date"><span><i>*</i> 费用结束日期</span><input :value="form.expenseEndDate" type="date" class="expense-input" aria-required="true" :aria-invalid="Boolean(rangeError)" :aria-describedby="rangeHint ? 'expense-range-hint' : undefined" @input="changeExpenseDate('expenseEndDate', $event.target.value)" /></label>
            <label class="expense-field expense-field-days"><span>出差天数</span><input :value="rangeDays === null ? '待计算' : `${rangeDays} 天`" class="expense-input bg-slate-50" readonly :aria-describedby="rangeHint ? 'expense-range-hint' : undefined" /></label>
            <small v-if="rangeHint" id="expense-range-hint" class="expense-date-hint w-full text-xs" :class="rangeError ? 'text-rose-600' : 'text-slate-500'" :role="rangeError ? 'alert' : 'status'">{{ rangeHint }}</small>
          </div>
          <label v-else class="expense-field expense-field-days max-w-[170px]"><span><i>*</i> 出差天数</span><input v-model.number="form.travelDays" class="expense-input" min="1" placeholder="请输入出差天数" type="number" /></label>
          <label class="expense-field expense-field-note expense-base-text"><span>备注说明（选填）</span><textarea v-model.trim="form.note" maxlength="200" :rows="tableDesktop ? 1 : 3" class="expense-input min-h-[90px] resize-none py-2" placeholder="补充业务背景或超标准原因" /><small class="text-right">{{ form.note.length }} / 200</small></label>
          <div v-if="tableDesktop && !confirmed" class="expense-confirm-start"><button type="button" class="expense-button-primary" @click="setConfirmed"><CircleCheck class="h-4 w-4" />{{ "确认申请信息，开始上传" }}</button></div>
        </div>
        </div>
      </section>

      <section v-show="confirmed || !tableDesktop" id="expense-invoice-details" class="expense-panel expense-application-pane flex min-h-0 flex-col overflow-hidden" aria-label="票据上传与费用明细">
        <div class="expense-pane-content expense-invoice-content flex min-h-0 flex-1 flex-col">
        <header class="expense-panel-header"><span class="expense-step-number">02</span><div><h2 ref="invoiceSectionHeading" :tabindex="tableDesktop ? -1 : undefined" class="text-base font-bold text-slate-900">票据上传与费用明细</h2><p class="mt-0.5 text-xs text-slate-400">{{ '上传票据后可直接核对识别结果' }}</p></div></header>
        <div :ref="tableDesktop ? 'expenseTableViewport' : null" class="expense-invoice-scroll min-h-0 flex-1 overflow-y-auto">
          <div class="expense-upload-content border-b border-slate-100 p-4">
            <ExpenseUploadZone :confirmed="confirmed" :template-ready="referencesReady" :busy="ocrBusy" @files="selectFiles" @blocked="formError = '请先确认申请信息，再上传票据。'" @download="downloadTemplate" />
            <div v-if="invoiceBuyerProblems.length" class="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800" role="alert" aria-label="票据公司校验">
              <p>有 {{ invoiceBuyerProblems.length }} 条费用的票据购买方需要处理，处理后才能提交。</p>
              <button type="button" class="mt-2 font-semibold underline" @click="openExpenseDetail(invoiceBuyerProblems[0].index)">查看第 {{ invoiceBuyerProblems[0].index + 1 }} 条：{{ invoiceBuyerProblems[0].message }}</button>
            </div>
            <div v-if="uploadProgress" class="expense-ocr-progress mt-2 flex items-center gap-3 text-xs text-slate-600" role="status">
              <div class="expense-ocr-progress-labels"><span>已处理 <strong class="font-semibold tabular-nums">{{ uploadProgress.done }}</strong> / <span class="tabular-nums">{{ uploadProgress.total }}</span> 张</span><span class="hidden font-semibold tabular-nums text-blue-600 md:inline">{{ uploadProgressPercentage }}%</span></div>
              <progress :value="uploadProgress.done" :max="uploadProgress.total" class="expense-ocr-progress-bar h-1 flex-1" aria-label="票据识别进度" :aria-valuetext="`已处理 ${uploadProgress.done} / ${uploadProgress.total} 张`">{{ uploadProgressPercentage }}%</progress>
            </div>
            <section v-if="tableDesktop && duplicateReviews.length" class="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3" aria-label="重复票据核对">
              <div class="flex min-w-0 items-center gap-3"><span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-blue-50 text-blue-600"><Copy class="h-4 w-4" /></span><div><h3 class="text-sm font-semibold text-slate-800">重复票据 <span class="ml-1 text-blue-600">{{ duplicateReviews.length }} 张</span></h3><p class="mt-0.5 text-xs text-slate-500">已去重，报销金额未重复计入</p></div></div><button type="button" class="expense-button-secondary shrink-0" @click="duplicateReviewOpen = true">查看原件对比<ChevronRight class="h-4 w-4" /></button>
            </section>
            <details v-if="(tableDesktop ? otherImportProblems : skippedImportProblems).length" class="mt-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
              <summary class="cursor-pointer font-semibold">{{ (tableDesktop ? otherImportProblems : skippedImportProblems).length }} 项未导入 · 查看原因</summary>
              <ul class="mt-2 space-y-1.5 break-words"><li v-for="(problem, index) in (tableDesktop ? otherImportProblems : skippedImportProblems)" :key="index"><strong>{{ problem.file }}</strong>：{{ problem.message }}</li></ul>
            </details>
          </div>
          <div class="expense-application-metrics grid grid-cols-2 gap-2 border-b border-slate-100 p-4 sm:grid-cols-4">
            <div class="expense-metric"><span>已上传</span><strong>{{ uploadedInvoiceCount }}</strong><small>张票据</small></div>
            <section class="expense-metric" aria-label="票据信息汇总" title="按费用明细的识别状态统计，包含人工补录；无需发票的费用不计入">
              <span>票据信息</span>
              <div class="expense-recognition-summary">
                <div class="expense-recognition-count expense-recognition-count-complete"><span>已齐全</span><strong>{{ invoiceSummary.complete }}</strong><small>条</small></div>
                <div class="expense-recognition-count expense-recognition-count-pending"><span>待补录</span><strong>{{ invoiceSummary.pending }}</strong><small>条</small></div>
                <div v-if="!tableDesktop && invoiceSummary.recognizing" class="expense-recognition-count expense-recognition-count-recognizing"><span>识别中</span><strong>{{ invoiceSummary.recognizing }}</strong><small>条</small></div>
              </div>
            </section>
            <div class="expense-metric"><span>报销金额</span><strong>{{ formatCurrency(totalAmount) }}</strong></div>
            <div class="expense-metric"><span>可抵扣税额</span><strong>{{ formatCurrency(totalTax) }}</strong></div>
          </div>
          <div class="p-4">
            <div class="mb-3 flex items-end justify-between gap-3"><div class="min-w-0"><div class="flex flex-wrap items-center gap-3"><h3 class="text-base font-bold text-slate-900">费用明细</h3><ExpenseBulkActions v-if="tableDesktop" :active="bulkActive" :count="bulkSelected.length" :hidden-count="bulkHiddenCount" :disabled="bulkDisabled || !form.items.length" @toggle="toggleBulk" @delete="requestBulkDelete" @edit="openBulkField" /></div><p class="mt-0.5 text-xs text-slate-400">{{ returnedIssueItems.length ? '点击标记为“需修改”的费用，查看退回原因并修改' : '识别结果可直接在当前页面修改' }}</p></div><div class="flex shrink-0 items-center gap-2"><span v-if="returnedIssueItems.length" class="rounded-md bg-amber-50 px-2 py-1 text-xs font-semibold text-amber-700">{{ returnedIssueItems.length }} 条需修改</span><span class="text-xs font-semibold text-blue-700">{{ form.items.length }} 条</span></div></div>
            <div v-if="!form.items.length" class="flex min-h-[190px] flex-col items-center justify-center rounded-lg border border-dashed border-slate-300 bg-slate-50/60 px-6 text-center"><h3 class="text-sm font-bold text-slate-700">还没有费用明细</h3><p class="mt-1 text-xs text-slate-400">上传票据即可自动生成，也可以手工新增费用。</p></div>
            <div v-else :ref="tableDesktop ? null : 'expenseTableViewport'" class="expense-items-table-viewport expense-table-scroll min-w-0 overflow-x-hidden rounded-lg border border-slate-200 bg-white">
              <table ref="expenseItemsTable" class="expense-table expense-grid-table expense-application-items-table table-fixed border-separate border-spacing-0" :style="{ minWidth: `${tableDesktop ? applicationTableWidth : 1230}px` }">
                <caption class="sr-only">费用明细列表</caption>
                <colgroup><template v-if="tableDesktop"><col v-for="column in applicationDesktopColumns" :key="column.key" :style="expenseColumnStyle(column, applicationDesktopColumns, measuredTableWidth)" /></template><template v-else><col v-for="(width, index) in [190, 150, 210, 150, 200, 130, 100]" :key="index" :style="{ width: `${width}px` }" /></template></colgroup>
                <thead ref="expenseTableHeading" class="sticky top-0 z-10 bg-white" :style="tableDesktop ? { transform: `translateY(${expenseHeadingOffset}px)` } : undefined">
                  <template v-if="tableDesktop">
                    <tr class="expense-table-heading-row">
                      <th v-for="column in applicationDesktopColumns" :key="column.key" scope="col" :class="{ 'text-right': column.money, 'expense-inline-actions': column.key === 'actions' }" :aria-sort="column.key === 'date' ? expenseDateSort : undefined">
                        <input v-if="column.key === 'selection'" type="checkbox" class="accent-blue-600" aria-label="选择本页费用" :checked="bulkAllPage" :indeterminate="bulkSomePage" :disabled="bulkDisabled || !pagedExpenseItems.length" @change="bulk.togglePage($event.target.checked)" />
                        <div v-else-if="['matterGroup', 'category', 'accountingSubject'].includes(column.key)" class="grid gap-1 py-1">
                          <span><span v-if="column.required" class="text-rose-500" aria-hidden="true">* </span>{{ column.label }}</span>
                          <PlatformTableFilterMenu v-if="column.key === 'matterGroup'" v-model="expenseMatterFilter" size="compact" :options="matterFilterOptions" menu-width="190" aria-label="筛选事项分组" clear-button-label="清除事项分组筛选" />
                          <PlatformTableFilterMenu v-else-if="column.key === 'category'" v-model="desktopCategoryFilter" size="compact" :options="desktopCategoryOptions" menu-width="190" aria-label="筛选费用类型" clear-button-label="清除费用类型筛选" />
                          <PlatformTableFilterMenu v-else v-model="accountingSubjectFilter" size="compact" :options="accountingSubjectFilterOptions" menu-width="240" aria-label="筛选财务核算科目" clear-button-label="清除财务核算科目筛选" />
                        </div>
                        <ExpenseTableDateSort v-else-if="column.key === 'date'" v-model="expenseDateSort" :required="column.required" />
                        <template v-else><span v-if="column.required" class="text-rose-500" aria-hidden="true">* </span>{{ column.label }}<span v-if="column.key === 'receipts' && column.required" class="sr-only">（必填）</span></template>
                      </th>
                    </tr>
                  </template>
                  <template v-else>
                    <tr class="expense-table-heading-row"><th>费用类型</th><th class="text-right">报销金额</th><th>票据信息</th><th>识别状态</th><th>抵扣状态</th><th>费用发生日期</th><th class="text-right">附件</th></tr>
                    <tr class="expense-table-filter-row"><th><ExpenseSelect v-model="expenseCategoryFilter" :anchor-offset="expenseHeadingOffset" :options="expenseCategoryFilterOptions" variant="table" aria-label="筛选费用类型" :min-menu-width="180" /></th><th></th><th></th><th><ExpenseSelect v-model="expenseRecognitionFilter" :anchor-offset="expenseHeadingOffset" :options="recognitionFilterOptions" variant="table" aria-label="筛选识别状态" :min-menu-width="180" /></th><th><ExpenseSelect v-model="expenseDeductionFilter" :anchor-offset="expenseHeadingOffset" :options="deductionFilterOptions" variant="table" aria-label="筛选抵扣状态" :min-menu-width="180" /></th><th></th><th></th></tr>
                  </template>
                </thead>
                <tbody>
                  <tr v-for="({ item, index, deduction, allocationGroups }) in applicationRows" :key="item.id" class="transition-colors hover:bg-blue-50/50" :class="{ 'cursor-pointer': !tableDesktop, 'expense-return-row': hasReturnedItemIssue(index) }" :tabindex="tableDesktop ? undefined : 0" @click="!tableDesktop && openExpenseDetail(index)" @keydown.enter.self.prevent="!tableDesktop && openExpenseDetail(index)" @keydown.space.prevent.self="!tableDesktop && openExpenseDetail(index)">
                    <td v-if="tableDesktop && bulkActive" @click.stop @keydown.stop><input type="checkbox" class="accent-blue-600" :aria-label="`选择第${index + 1}条费用`" :checked="bulk.isSelected(item)" :disabled="bulkDisabled" @change="bulk.toggle(item, $event.target.checked)" /></td>
                    <td v-if="tableDesktop" @click.stop @keydown.stop>
                      <ExpenseMatterGroupSelect v-model="item.matterGroupId" :groups="form.matterGroups"
                        :aria-label="'第' + (index + 1) + '条费用的事项分组'" :disabled="!confirmed || ocrBusy || saving"
                        @create="openMatterDialog(item)" />
                    </td>
                    <td v-if="tableDesktop" class="expense-inline-description">
                      <ExpenseInlineDescription v-model="item.description" :label="`第${index + 1}条费用的费用说明`" :disabled="ocrBusy || saving" :invalid="showRequiredErrors && !item.description?.trim()" :described-by="showRequiredErrors && !item.description?.trim() ? `inline-description-${index}` : undefined" />
                      <small v-if="showRequiredErrors && !item.description?.trim()" :id="`inline-description-${index}`" class="text-rose-600" role="alert">请填写费用说明</small>
                    </td>
                    <td v-if="tableDesktop" @click.stop @keydown.stop>
                      <input v-model="item.date" class="expense-cell-input" type="date" :aria-label="'第' + (index + 1) + '条费用的费用发生日期'"
                        :disabled="ocrBusy || saving" :aria-invalid="showRequiredErrors && !item.date || undefined" />
                    </td>
                    <td>
                      <div v-if="tableDesktop" @click.stop @keydown.stop>
                        <ExpenseCategoryPicker class="expense-inline-category" wrap-label :model-value="item.category" @update:model-value="selectExpenseCategory(item, $event, accountingSubjectDefaults, tableDesktop)" :options="categoryOptions" variant="table" :aria-label="`第${index + 1}条费用的费用类型`" :disabled="ocrBusy || saving" :invalid="showRequiredErrors && expenseCategoryNeedsSelection(item.category)" :described-by="showRequiredErrors && expenseCategoryNeedsSelection(item.category) ? `inline-category-${index}` : undefined" />
                        <small v-if="showRequiredErrors && expenseCategoryNeedsSelection(item.category)" :id="`inline-category-${index}`" class="text-rose-600" role="alert">请选择费用类型</small>
                      </div>
                      <div v-else class="flex min-w-0 items-center gap-2"><strong class="block min-w-0 truncate text-slate-800" :title="item.category">{{ item.category || '未选择类型' }}</strong><span v-if="hasReturnedItemIssue(index)" class="expense-return-badge"><MessageSquareWarning class="h-3 w-3" />需修改</span></div>
                      <span v-if="tableDesktop && hasReturnedItemIssue(index)" class="expense-return-badge"><MessageSquareWarning class="h-3 w-3" />需修改</span>
                      <small v-if="!tableDesktop" class="mt-1 block whitespace-pre-wrap wrap-anywhere text-xs text-slate-400">{{ item.description || '未填写费用说明' }}</small><small v-if="hasReturnedItemIssue(index)" class="expense-return-reason" :title="returnReasonForItem(index)">退回原因：{{ returnReasonForItem(index) }}</small>
                    </td>
                    <td v-if="tableDesktop" @click.stop @keydown.stop>
                      <ExpenseAccountingSubjectField :model-value="effectiveAccountingSubject(item)" :category="item.category" compact :clearable="Boolean(item.accountingSubject)"
                        :options="accountingSubjectOptions" :disabled="ocrBusy || saving" :label="`第${index + 1}条费用的财务核算科目`"
                        @select-category="selectExpenseCategory(item, $event, accountingSubjectDefaults, true)" @update:model-value="setAccountingSubject(item, $event)" />
                    </td>
                    <template v-if="tableDesktop"><td v-for="column in applicationMoneyColumns" :key="column.key" class="text-right" @click.stop @keydown.stop>
                      <ExpenseApplicationAmountInput v-model="form.items[index]" :field="column.field" :label="`第${index + 1}条费用的${column.label}`"
                        :company="form.company" compact :disabled="ocrBusy || saving" />
                    </td></template>
                    <ExpenseDepartmentAllocationCell v-if="tableDesktop && allocationGroups.length > 1"
                      :groups="allocationGroups" :department-width="applicationDepartmentWidth">
                      <template #departments>
                        <ExpenseAccountingDepartmentCell v-model="form.items[index]" hide-summary :departments="departments" :employees="employees"
                          :default-bearer="defaultDepartmentBearer" :label="'第' + (index + 1) + '条费用的费用归属'" required
                          :show-required-errors="showRequiredErrors" :disabled="ocrBusy || saving" @dirty-change="ownershipDialogDirty = $event" />
                      </template>
                      <template #bearers>
                        <ExpenseItemBearersField v-model="form.items[index]" hide-summary select-department-first
                          :default-bearer="defaultDepartmentBearer" :departments="departments" :employees="employees"
                          :label="'第' + (index + 1) + '条费用的费用承担人'" required :show-required-errors="showRequiredErrors" :disabled="ocrBusy || saving" />
                      </template>
                    </ExpenseDepartmentAllocationCell>
                    <td v-if="tableDesktop && allocationGroups.length <= 1" @click.stop @keydown.stop>
                      <ExpenseAccountingDepartmentCell v-model="form.items[index]" :departments="departments" :employees="employees" :default-bearer="defaultDepartmentBearer"
                        :label="'第' + (index + 1) + '条费用的费用归属'" required :show-required-errors="showRequiredErrors" :disabled="ocrBusy || saving"
                        @dirty-change="ownershipDialogDirty = $event" />
                    </td>
                    <td v-if="tableDesktop && allocationGroups.length <= 1" @click.stop @keydown.stop>
                      <ExpenseItemBearersField v-model="form.items[index]" select-department-first :default-bearer="defaultDepartmentBearer" :departments="departments" :employees="employees"
                        :label="'第' + (index + 1) + '条费用的费用承担人'" required :show-required-errors="showRequiredErrors" :disabled="ocrBusy || saving" />
                    </td>
                    <td v-if="tableDesktop" @click.stop @keydown.stop>
                      <ExpenseAttributionFields v-if="item.expenseAttribution === 'project'" v-model="form.items[index]" project-only compact wrap-label :field-id="`inline-project-${item.id}`"
                        :label="`第${index + 1}条费用的工程项目`" :project-search-key="projectSearchKey"
                        :show-required-errors="showRequiredErrors" :disabled="ocrBusy || saving" />
                      <div v-else class="whitespace-pre-wrap wrap-anywhere">—</div>
                    </td>
                    <template v-if="tableDesktop">
                      <td v-for="column in EXPENSE_FILE_COLUMNS" :key="column.key" @click.stop @keydown.stop>
                        <ExpenseItemFileLink :item="item" :index="index" :kind="column.key" @preview="previewFiles = $event" />
                      </td>
                    </template>
                    <td v-if="!tableDesktop" class="text-right font-semibold">{{ formatCurrency(item.amount) }}</td>
                    <td v-if="!tableDesktop"><strong class="block truncate whitespace-nowrap text-xs text-slate-700" :title="item.invoiceNo || ''">{{ item.requiresInvoice === false ? '无需发票' : item.invoiceNo || '号码待补充' }}</strong><small class="mt-1 block truncate whitespace-nowrap text-xs text-slate-400">{{ item.requiresInvoice === false ? '自驾补贴' : item.invoiceType || '票种待补充' }}</small><small v-if="item.requiresInvoice !== false" class="mt-1 block truncate whitespace-nowrap text-xs text-slate-400">开票日期：{{ item.invoiceDate || '未填写' }}</small></td>
                    <td v-if="!tableDesktop"><span class="inline-flex whitespace-nowrap rounded-md px-2 py-1 text-xs font-semibold" :class="expenseRecognitionClass(item)">{{ expenseRecognitionLabel(item) }}</span></td>
                    <td v-if="!tableDesktop"><span class="inline-flex items-center gap-1 whitespace-nowrap rounded-md px-2 py-1 text-xs font-semibold" :class="deduction.className" :title="deduction.reason"><TriangleAlert v-if="deduction.needsAttention" class="h-3 w-3 shrink-0" />{{ deduction.status }}</span><small v-if="deduction.needsAttention" class="mt-1 block truncate text-xs text-amber-700" :title="deduction.reason">{{ deduction.reason }}</small></td>
                    <td v-if="!tableDesktop">{{ item.date || '-' }}</td>
                    <td v-if="!tableDesktop" class="text-right text-xs text-slate-500">{{ expenseAttachmentCount(item) }} 个</td>
                    <td v-if="tableDesktop" class="expense-inline-actions"><button type="button" class="expense-inline-edit" :aria-label="`编辑第${index + 1}条费用`" aria-haspopup="dialog" :disabled="saving || ocrBusy" @click.stop="openExpenseDetail(index)" @keydown.stop>编辑</button></td>
                  </tr>
                  <tr v-if="!visibleExpenseItems.length"><td :colspan="tableDesktop ? applicationDesktopColumns.length : 7" class="h-40 text-center text-sm text-slate-400">没有符合筛选条件的费用明细</td></tr>
                </tbody>
              </table>
            </div>
            <ExpensePagination :page="expensePage" :pages="expensePages" :total="visibleExpenseItems.length" aria-label="申请费用明细分页" @change="setExpensePage" />
            <ExpenseItemDrawer :validate-receipt-upload="validateExpenseReceiptUpload"
              :show-expense-attribution="false" :show-required-errors="showRequiredErrors" :invoice-tax-rules="session.invoiceTaxRulesVersion >= 1"
              v-if="selectedExpenseItem" v-model="form.items[expenseDetailIndex]" :index="expenseDetailIndex" :categories="categoryOptions" :company="form.company"
              :matter-groups="form.matterGroups" :allow-create-matter-group="tableDesktop" @create-matter-group="openMatterDialog(selectedExpenseItem)"
              :return-reason="selectedExpenseReturnReason" :suspended="Boolean(previewFiles || matterDialog) || removeExpenseIndex >= 0 || duplicateReviewOpen || detailBearerDialogOpen"
              @category-change="fillExpenseAccountingSubject(selectedExpenseItem, accountingSubjectDefaults, $event?.previousCategory, tableDesktop)" @close="closeExpenseDetail" @remove="requestRemoveLine(expenseDetailIndex)"

              @preview="previewProof" @recognize="recognizeExpenseReceipt">
              <template #finance-fields>
                <div class="expense-field">
                  <span>财务核算科目</span>
                  <ExpenseAccountingSubjectField :model-value="effectiveAccountingSubject(selectedExpenseItem)" :category="selectedExpenseItem.category" :clearable="Boolean(selectedExpenseItem.accountingSubject)"
                    :options="accountingSubjectOptions" :disabled="ocrBusy || saving" label="财务核算科目"
                    @select-category="selectExpenseCategory(selectedExpenseItem, $event, accountingSubjectDefaults, true)" @update:model-value="setAccountingSubject(selectedExpenseItem, $event)" />
                </div>
                <template v-if="tableDesktop"><div v-for="column in applicationMoneyColumns" :key="column.key" class="expense-field"><span><i v-if="column.required" class="text-rose-500" aria-hidden="true">*</i> {{ column.label }}（元）</span>
                  <ExpenseApplicationAmountInput v-model="form.items[expenseDetailIndex]" :field="column.field" :label="column.label"
                    :company="form.company" :disabled="ocrBusy || saving" />
                </div></template>
                <template v-else>
                <div class="expense-field"><span>不含税价（元）</span><output class="expense-input bg-slate-50" aria-label="不含税价">{{ formatCurrency(applicationAmountFor(selectedExpenseItem, 'amountWithoutTax', form.company)) }}</output></div>
                <div class="expense-field"><span>抵扣税额（元）</span><output class="expense-input bg-slate-50" aria-label="抵扣税额">{{ formatCurrency(invoiceDeductionState(selectedExpenseItem, { company: form.company }).deductibleTax) }}</output></div>
                <div class="expense-field"><span>价税合计（元）</span><input v-if="selectedExpenseItem.requiresInvoice === false" v-model.number="selectedExpenseItem.amount" type="number" min="0" step="0.01" class="expense-input" aria-label="价税合计" :disabled="ocrBusy || saving" /><output v-else class="expense-input bg-slate-50" aria-label="价税合计">{{ accountingInvoiceAmount(selectedExpenseItem, selectedExpenseItem.invoiceAmount) }}</output></div>
                </template>
              </template>
              <template #ownership-fields>
                <ExpenseOwnershipFields v-if="tableDesktop && expenseDepartmentAllocations(selectedExpenseItem, employees).length"
                  v-model="form.items[expenseDetailIndex]" :departments="departments" :employees="employees"
                  :default-bearer="defaultDepartmentBearer" :show-required-errors="showRequiredErrors" :disabled="ocrBusy || saving"
                  @open-change="detailBearerDialogOpen = $event" />
                <template v-else>
                <div class="expense-field">
                  <span><i class="text-rose-500" aria-hidden="true">*</i> 费用归属</span>
                  <ExpenseAccountingDepartmentField v-model="form.items[expenseDetailIndex]" :select-departments="tableDesktop" :select-people="tableDesktop" :stacked-departments="tableDesktop"
                    :departments="departments" :employees="employees" :default-bearer="tableDesktop ? defaultDepartmentBearer : null"
                    :size="tableDesktop ? 'form' : 'filter'" required :show-required-errors="showRequiredErrors" :disabled="ocrBusy || saving" />
                </div>
                <ExpenseAttributionFields v-if="!tableDesktop && selectedExpenseItem.expenseAttribution === 'project'" v-model="form.items[expenseDetailIndex]"
                  project-only :field-id="`mobile-project-${selectedExpenseItem.id}`" label="工程项目" :project-search-key="projectSearchKey" :menu-z-index="205"
                  :show-required-errors="showRequiredErrors" :disabled="ocrBusy || saving" />
                <div class="expense-field">
                  <span><i class="text-rose-500" aria-hidden="true">*</i> 费用承担人</span>
                  <ExpenseItemBearersField v-model="form.items[expenseDetailIndex]" :select-department-first="tableDesktop" :boxed="tableDesktop"
                    :default-bearer="defaultDepartmentBearer" :departments="departments" :employees="employees" required
                    :show-required-errors="showRequiredErrors" :disabled="ocrBusy || saving" @open-change="detailBearerDialogOpen = $event" />
                </div>
                </template>
              </template>
              <template #project-field>
                <ExpenseAttributionFields v-model="form.items[expenseDetailIndex]" project-only :field-id="`detail-project-${selectedExpenseItem.id}`"
                  label="工程项目" :project-search-key="projectSearchKey"  :menu-z-index="195"
                  :show-required-errors="showRequiredErrors" :disabled="ocrBusy || saving" />
              </template>
            </ExpenseItemDrawer>
            <div class="mt-3 flex flex-wrap gap-2"><button type="button" class="expense-button-dashed" :disabled="!confirmed" @click="addLine()"><Plus class="h-4 w-4" />新增一行</button><button v-if="tableDesktop" type="button" class="expense-button-dashed"
              :disabled="!confirmed || ocrBusy || saving || form.matterGroups.length >= 50" @click="openMatterDialog()"><Plus class="h-4 w-4" />新建事项</button><button v-if="!tableDesktop && categoryOptions.some(isMileageCategory)" type="button" class="expense-button-dashed" :disabled="!confirmed" @click="addMileageLine"><Plus class="h-4 w-4" />添加自驾补贴</button></div>
          </div>
        </div>
        <div v-if="form.items.length" class="expense-invoice-scrollbar shrink-0 border-t border-slate-200 bg-white px-4 pb-2 pt-1">
          <div ref="expenseTableScrollbar" class="expense-table-horizontal-scroll h-4 overflow-x-scroll overflow-y-hidden border-x border-transparent bg-slate-50" role="region" aria-label="横向滚动费用明细" tabindex="0"><div class="h-px" :style="{ width: `${tableDesktop ? applicationTableWidth : 1230}px` }" /></div>
        </div>
        </div>
      </section>
    </div>

    <footer v-show="confirmed || !tableDesktop" class="expense-panel expense-application-actions flex shrink-0 flex-wrap items-center justify-between gap-3 px-4 py-3"><div class="flex items-baseline gap-2 text-sm text-slate-500"><span>共 {{ form.items.length }} 条费用</span><strong class="text-xl text-blue-700">{{ formatCurrency(totalAmount) }}</strong></div><div class="flex flex-wrap gap-2"><button type="button" class="expense-button-secondary" :disabled="saving || ocrBusy" @click="emit('new-claim')"><LogOut class="h-4 w-4" />退出编辑</button><button type="button" class="expense-button-secondary" :disabled="saving || ocrBusy" @click="saveDraft"><Save class="h-4 w-4" />{{ ocrBusy ? "识别中..." : saving ? "保存中..." : "保存草稿" }}</button><button type="button" class="expense-button-primary" :disabled="saving || ocrBusy" @click="submitClaim"><Send class="h-4 w-4" />{{ ocrBusy ? "识别中..." : saving ? "处理中..." : "提交审批" }}</button></div></footer>

    <Teleport to="body">
      <Transition name="expense-toast">
        <div v-if="formError || statusMessage" class="expense-toast" :class="formError ? 'expense-toast-warning' : ''" :role="formError ? 'alert' : 'status'">
          <Info v-if="formError" class="h-4 w-4 shrink-0" />
          <CircleCheck v-else class="h-4 w-4 shrink-0" />
          <span class="expense-toast-message">{{ formError || statusMessage }}</span>
          <button type="button" class="expense-toast-close" aria-label="关闭提示" @click="clearMessages"><X class="h-3.5 w-3.5" /></button>
        </div>
      </Transition>
    </Teleport>

    <ExpenseAttachmentPreview :open="Boolean(previewFiles)" :title="previewFiles?.title" :files="previewFiles?.files || []" :selected-file="previewFiles?.selectedFile" @close="previewFiles = null" />
    <ExpenseBulkEditDialog v-if="bulkField" :field="bulkField" :count="bulkSelected.length" :groups="form.matterGroups" :categories="categoryOptions" :subjects="accountingSubjectOptions" :departments="departments" :employees="employees" :save-disabled="bulkDisabled" @dirty-change="bulkDialogDirty = $event" @cancel="closeBulkField" @apply="applyBulkField" />
    <ExpenseDuplicateReview v-if="tableDesktop && duplicateReviewOpen && duplicateReviews.length" :records="duplicateReviews" @close="duplicateReviewOpen = false" />
    <PlatformConfirmDialog v-if="tableDesktop || bulkDeleteKeys" :open="Boolean(bulkDeleteKeys)" title="删除所选费用？"
      :message="`将删除勾选的 ${bulkDeleteKeys?.length || 0} 条费用及对应附件。删除后需保存草稿或提交申报，当前编辑中不可撤销。`"
      @cancel="bulkDeleteKeys = null" @confirm="confirmBulkDelete" />
    <ExpenseMatterGroupDialog v-if="tableDesktop && matterDialog" :groups="form.matterGroups"
      :create-hint="matterDialog.itemId ? '创建后，当前费用及之后新增的费用归入该事项。' : '创建后，未分组的费用及之后新增的费用归入该事项。'"
      @close="matterDialog = null" @confirm="confirmMatterGroup" />
    <Teleport to="body"><div v-if="removeExpenseIndex >= 0" class="fixed inset-0 z-[205] flex items-center justify-center bg-slate-950/35 p-4" v-backdrop-dismiss="cancelRemoveLine"><section class="w-full max-w-sm rounded-lg bg-white p-5 shadow-xl" role="dialog" aria-modal="true" aria-label="确认删除费用" @click.stop><h2 class="text-base font-bold text-slate-900">删除这条费用明细？</h2><p class="mt-2 text-sm text-slate-500">删除后需要重新上传或手工添加，当前操作不可撤销。</p><footer class="mt-5 flex justify-end gap-2"><button type="button" class="expense-button-secondary" @click="cancelRemoveLine">取消</button><button type="button" class="expense-button-warning" @click="confirmRemoveLine">确认删除</button></footer></section></div></Teleport>
  </div>
</template>

<style scoped>
@media (min-width: 768px) {
  /* Clip horizontal overflow at the pane, allowing the complete header to
     follow the visible vertical viewport without a nested clipping frame. */
  .expense-invoice-scroll { overflow-x: hidden; }
  .expense-upload-content, .expense-application-metrics { position: sticky; left: 0; }
  .expense-items-table-viewport { overflow: visible; }
  .expense-application-items-table { width: 100%; --expense-cell-padding: 6px; font-size: 13px; }
  .expense-application-items-table th, .expense-application-items-table :deep(td) { padding-inline: var(--expense-cell-padding); }
  .expense-application-items-table :deep(td) { padding-block: 7px; }
  .expense-application-items-table th { white-space: normal; }
  .expense-application-items-table .expense-cell-input[type="date"] { padding-inline: 4px; font-size: 12px; }
  .expense-application-items-table :deep(.text-right) { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .expense-application-items-table :deep(.expense-category-label) { gap: 4px; }
  .expense-application-items-table :deep(.expense-select-trigger) { gap: 2px; padding-inline: 4px; }
  .expense-application-items-table :deep(.expense-select-chevron) { width: 12px; height: 12px; }
  .expense-application-items-table :deep(.expense-category-label > span:last-child) { white-space: normal; overflow: visible; text-overflow: clip; }
  .expense-application-items-table :deep(.expense-inline-category .expense-select-trigger) { padding-inline: 2px; }
  .expense-application-items-table :deep(.expense-inline-category .expense-select-chevron) { width: 10px; }
  .expense-application-items-table :deep(.expense-select-value .expense-category-label) { gap: 2px; }
  .expense-application-items-table :deep(.expense-select-value .expense-category-symbol) { width: 16px; height: 16px; }
  .expense-application-items-table :deep(.expense-bearers-summary-person),
  .expense-application-items-table :deep(.expense-allocation-bearer) {
    max-width: 100%;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .expense-application-items-table .expense-return-reason { white-space: normal; overflow-wrap: anywhere; overflow: visible; text-overflow: clip; }

  /* Search inputs are single-line. Let the selected label size the frame while closed. */
  .expense-application-items-table :deep(.platform-picker-control[data-expense-picker-label]:has(input[aria-expanded="false"])) {
    height: auto;
  }
  .expense-application-items-table :deep(.platform-picker-control[data-expense-picker-label]:has(input[aria-expanded="false"]))::before {
    content: attr(data-expense-picker-label);
    width: 100%;
    min-width: 0;
    padding: 5px 30px 5px 9px;
    font-size: 13px;
    line-height: 1.4;
    white-space: normal;
    overflow-wrap: anywhere;
    pointer-events: none;
  }
  .expense-application-items-table :deep([data-expense-picker-label] input.platform-picker-trigger[aria-expanded="false"]) {
    position: absolute;
    inset: 0;
    color: transparent;
  }
  .expense-application-items-table :deep([data-expense-picker-label] input.platform-picker-trigger[aria-expanded="false"])::placeholder {
    color: transparent;
  }
  .expense-application-items-table :deep(.platform-picker-control:has(button.platform-picker-trigger)) { height: auto; }
  .expense-application-items-table :deep(button.platform-picker-trigger) {
    min-height: var(--mj-filter-compact-height, 30px);
    padding-block: 5px;
    white-space: normal;
    overflow: visible;
    overflow-wrap: anywhere;
    text-overflow: clip;
  }
  .expense-inline-actions { position: sticky; right: 0; z-index: 1; background: white; box-shadow: -1px 0 0 var(--color-slate-200); text-align: center; }
  .expense-inline-edit { min-height: 30px; padding: 0 5px; border-radius: 6px; color: var(--color-blue-600); font-size: 12px; font-weight: 600; }
  .expense-inline-edit:hover { background: var(--color-blue-50); }
  .expense-inline-edit:disabled { opacity: .6; cursor: not-allowed; }
  .expense-items-table-viewport thead { position: relative; background: #fff; box-shadow: 0 1px 0 var(--color-slate-200); }
  .expense-ocr-progress { display: grid; gap: 8px; margin-top: 12px; border: 1px solid var(--color-slate-200); border-radius: 8px; padding: 10px 12px; background: var(--color-slate-50); }
  .expense-ocr-progress-labels { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
  .expense-ocr-progress-labels strong { color: var(--color-slate-800); }
  .expense-ocr-progress-bar { display: block; width: 100%; height: 6px; overflow: hidden; appearance: none; border: 0; border-radius: 999px; background: var(--color-slate-200); color: var(--color-blue-600); }
  .expense-ocr-progress-bar::-webkit-progress-bar { border-radius: inherit; background: var(--color-slate-200); }
  .expense-ocr-progress-bar::-webkit-progress-value { border-radius: inherit; background: var(--color-blue-600); transition: width 220ms ease; }
  .expense-ocr-progress-bar::-moz-progress-bar { border-radius: inherit; background: var(--color-blue-600); }
}
@media (prefers-reduced-motion: reduce) {
  .expense-ocr-progress-bar::-webkit-progress-value { transition: none; }
}
.expense-recognition-summary { display: flex; flex-wrap: wrap; gap: 4px 12px; margin-top: 4px; }
.expense-recognition-count { display: flex; align-items: baseline; gap: 4px; white-space: nowrap; }
.expense-recognition-count strong { margin-top: 0; font-variant-numeric: tabular-nums; }
.expense-recognition-count small { margin-left: 0; }
.expense-recognition-count-complete strong { color: #047857; }
.expense-recognition-count-pending strong { color: #b45309; }
.expense-recognition-count-recognizing strong { color: #0369a1; }
.expense-return-row td { background: #fffbeb; }
.expense-return-row td:first-child { box-shadow: inset 3px 0 0 #f59e0b; }
.expense-return-badge { display: inline-flex; flex-shrink: 0; align-items: center; gap: 3px; border: 1px solid #fcd34d; border-radius: 4px; padding: 2px 4px; color: #b45309; background: #fff; font-size: 10px; font-weight: 650; white-space: nowrap; }
.expense-return-reason { display: block; overflow: hidden; color: #b45309; text-overflow: ellipsis; white-space: nowrap; }
.expense-application-layout { display: grid; grid-template-columns: minmax(0, 1fr); gap: 12px; }
.expense-application-pane, .expense-pane-content { min-width: 0; }
@media (min-width: 768px) {
  :global(.expense-main:has(.expense-application-page)) { overflow: clip; }
  :global(.expense-workspace:has(.expense-application-page)) { height: 100%; min-height: 0; }
  .expense-application-page {
    --expense-base-form-width: 780px;
    --expense-section-gap: 12px;
    --expense-form-gap: 12px;
    height: 100%;
    overflow: hidden;
  }
  .expense-application-layout {
    display: flex;
    flex-direction: column;
    gap: var(--expense-section-gap);
    overflow-y: auto;
    overflow-x: hidden;
  }
  .expense-application-pane { flex: none; width: 100%; overflow: clip; }
  .expense-basic-only #expense-basic-info { width: min(100%, var(--expense-base-form-width)); margin: auto; }
  .expense-basic-header { padding-block: 8px; }
  .expense-basic-heading { display: flex; min-width: 0; flex-wrap: wrap; align-items: baseline; gap: 4px var(--expense-form-gap); }
  .expense-basic-heading p { margin: 0; }
  .expense-base-fields { overflow: visible; padding: var(--expense-basic-padding); }
  .expense-base-text { grid-template-columns: minmax(0, 1fr) auto; }
  .expense-base-text > span { grid-column: 1; grid-row: 1; }
  .expense-base-text > small { grid-column: 2; grid-row: 1; align-self: center; }
  .expense-base-text > textarea {
    grid-column: 1 / -1;
    grid-row: 2;
    height: auto;
    min-height: var(--expense-base-control-height);
    max-height: var(--expense-base-text-max-height);
    field-sizing: content;
    resize: vertical;
    padding-block: 8px;
  }
  .expense-confirm-start { display: flex; flex: 0 0 100%; justify-content: end; }
  .expense-invoice-scroll { flex: none; overflow-y: hidden; }
  .expense-invoice-scrollbar { position: sticky; bottom: 0; z-index: 20; }
  .expense-application-actions { flex: none; }
}
</style>
