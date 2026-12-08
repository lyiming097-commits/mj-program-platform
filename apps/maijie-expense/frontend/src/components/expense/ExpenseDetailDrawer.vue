<script setup>
import { receiptEditFields } from "@/utils/approvalItemFields";
import { selectExpenseCategory } from "@/utils/expenseCategories";
import ExpenseCategoryPicker from "./ExpenseCategoryPicker.vue";
import ExpenseFinanceReviewGroups from "./ExpenseFinanceReviewGroups.vue";
import { approvalViewNodes, resolveApprovalNodeView } from "@/utils/approvalNodeView";
import ExpenseBulkActions from './ExpenseBulkActions.vue';
import ExpenseBulkEditDialog from './ExpenseBulkEditDialog.vue';
import { useExpenseBulkSelection } from '@/composables/useExpenseBulkSelection';
import { useApprovalBulkDeletion } from '@/composables/useApprovalBulkDeletion';
import { applyExpenseBulkEdit, EXPENSE_SELECTION_COLUMN } from '@/utils/expenseBulkEdit';
import ExpenseAccountingDepartmentField from "./ExpenseAccountingDepartmentField.vue";
import ExpenseItemBearersEditor from "./ExpenseItemBearersEditor.vue";
import ExpenseItemBearersField from "./ExpenseItemBearersField.vue";
import ExpenseBearersSummary from "./ExpenseBearersSummary.vue";
import ExpenseDepartmentAllocationCell from "./ExpenseDepartmentAllocationCell.vue";
import { accountingDepartmentFor, accountingDepartmentLabel as formatAccountingDepartment, defaultExpenseBearer, expenseBearerAllocationError, expenseDepartmentAllocations, expenseOwnershipColumnWidth, expenseOwnershipLabel, hasExpenseBearers, isDepartmentExpense, selectExpenseOwnership, syncFullExpenseBearer } from "@/utils/accountingDepartment";
import { useExpenseTableWidth } from "@/composables/useExpenseTableWidth";
import { useExpenseTableHeading } from "@/composables/useExpenseTableHeading";
import ExpenseApprovalFinanceFields from "./ExpenseApprovalFinanceFields.vue";
import ExpenseApprovalChecklist from "./ExpenseApprovalChecklist.vue";
import ExpenseApplicationAmountInput from "./ExpenseApplicationAmountInput.vue";
import ExpenseItemChangeLog from "./ExpenseItemChangeLog.vue";
import { groupExpenseComments } from "@/utils/expenseCommentGroups";
import ExpenseApprovalFieldDialog from "./ExpenseApprovalFieldDialog.vue";
import ExpenseApprovalBasicEditor from "./ExpenseApprovalBasicEditor.vue";
import ExpenseWithdrawalDialog from "./ExpenseWithdrawalDialog.vue";
import ExpenseMatterGroupLabel from "./ExpenseMatterGroupLabel.vue";
import { matterGroupFor } from "@/utils/expenseMatterGroups";
import ExpenseCategoryLabel from "./ExpenseCategoryLabel.vue";
import ExpenseAttributionFields from "./ExpenseAttributionFields.vue";
import ExpenseMatterGroupSelect from "./ExpenseMatterGroupSelect.vue";
import ExpenseMatterGroupDialog from "./ExpenseMatterGroupDialog.vue";
import ExpenseSelect from "./ExpenseSelect.vue";
import { useApprovalItemDrafts } from "@/composables/useApprovalItemDrafts";
import { expenseRecipientNames } from "@/utils/expenseRecipients";
import { EXPENSE_ATTRIBUTION_OPTIONS, departmentExpenseLabel, expenseAttributionLabel, expenseDepartmentId, expenseDepartmentManager, flattenExpenseDepartments } from "@/utils/expenseAttribution";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, provide, nextTick, onBeforeUnmount, onMounted, reactive, readonly, ref, shallowRef, toRef, useTemplateRef, watch } from "vue";
import { Check, CheckCheck, ChevronDown, Clock3, MessageSquareWarning, Printer, RotateCcw, Undo2, UserPlus, X } from "lucide-vue-next";
import PlatformTableFilterMenu from "@platform-ui/PlatformTableFilterMenu.vue";
import ExpenseTableDateSort from "./ExpenseTableDateSort.vue";
import PlatformConfirmDialog from "@platform-ui/PlatformConfirmDialog.vue";

import ExpenseAttachmentPreview from "@/components/expense/ExpenseAttachmentPreview.vue";
import ExpenseItemFileLink from "./ExpenseItemFileLink.vue";
import ExpenseItemDrawer from "@/components/expense/ExpenseItemDrawer.vue";
import { isInvoiceOcrFile, readInvoiceReceipt, useInvoiceOcr } from "@/composables/useInvoiceOcr";
import { mergeReplacementInvoice } from "@/utils/invoiceRecognition";
import { inspectInvoiceBatch } from "@/utils/invoiceUploadBatch";
import ExpenseClaimPrint from "@/components/expense/ExpenseClaimPrint.vue";
import ExpensePrintMenu from "./ExpensePrintMenu.vue";
import ExpensePagination from "@/components/expense/ExpensePagination.vue";
import ExpenseEmployeePicker from "@/components/expense/ExpenseEmployeePicker.vue";
import ExpensePaymentForm from "@/components/expense/ExpensePaymentForm.vue";
import ExpenseConfirmDialog from "@/components/expense/ExpenseConfirmDialog.vue";
import { apiFetchRaw, apiPost } from "@/api";
import ExpenseStatusBadge from "@/components/expense/ExpenseStatusBadge.vue";
import ExpenseInvoiceTableCells from "./ExpenseInvoiceTableCells.vue";
import ExpenseInlineDescription from "./ExpenseInlineDescription.vue";
import ExpenseAccountingSubjectField from "./ExpenseAccountingSubjectField.vue";
import { EXPENSE_FINANCE_COLUMNS, EXPENSE_FILE_COLUMNS, EXPENSE_APPROVAL_MONEY_FIELDS, EXPENSE_DETAILS_COLUMN, EXPENSE_ITEM_COLUMNS, accountingInvoiceAmount, approvalAmountFor, expenseFinanceAmountLabel as approvalMoneyLabel,
  canEditExpenseFinanceAmount, expenseAccountingSubject, expenseAccountingSubjectFilterKey, expenseAccountingSubjectOptionsFor, expenseCategoryFilterKey, expenseCategoryOptionsFor, expenseColumnStyle, expenseFinanceTotals, expenseInvoiceSurplusLabel, sortExpenseEntries } from "@/utils/expenseItemTable";
import { attachmentKey } from "@/utils/attachmentFiles";
import { subjectOptionsFor, subjectDefaultsFor } from "@/utils/informationCatalogs";
import { formatCurrency, formatDateTime, sumBy } from "@/utils/formatters";
import { useExpensePagination } from "@/composables/useExpensePagination";
import { claimCashSubjectLabel, invoiceReceiptRequired } from "@/utils/expenseCashSubject";

const detailItemsTable = useTemplateRef("detailItemsTable");
const measuredTableWidth = useExpenseTableWidth(detailItemsTable);

const props = defineProps({
  claim: { type: Object, default: null },
  approvalMode: { type: Boolean, default: false },
  readonlyApproval: { type: Boolean, default: false },
  approverPeople: { type: Array, default: () => [] },
  organizationDepartments: { type: Array, default: () => [] },
  directoryLoading: { type: Boolean, default: false },
  directoryError: { type: String, default: "" },
  accountingSubjectDefaults: { type: Object, default: null },
  accountingSubjects: { type: Array, default: null },
});

const emit = defineEmits(["add-approver", "approve", "close", "return", "withdraw", "dirty-change", "busy-change", "retry-directory", "claim-updated"]);
const informationDirectory = shallowRef(null);
const subjectOptions = computed(() => subjectOptionsFor(informationDirectory.value, props.accountingSubjects));
const subjectDefaults = computed(() => subjectDefaultsFor(informationDirectory.value, props.accountingSubjectDefaults, subjectOptions.value));
provide('expense-classification-subjects', subjectOptions);
provide('expense-classification-defaults', subjectDefaults);
const accountingDepartments = computed(() => flattenExpenseDepartments(props.organizationDepartments));
const personPickerOpen = ref(false);
const basicDirty = shallowRef(false);
const basicFieldOpen = shallowRef(false);
const activeItemField = shallowRef(null);
const ownershipBearerDialogOpen = shallowRef(false);
const bulkField = shallowRef(''), bulkDialogDirty = shallowRef(false), bulkApplied = shallowRef(false);
const basicSaving = shallowRef(false);
const deleteTarget = shallowRef(null), deleteSaving = shallowRef(false), deleteError = shallowRef("");
let deleteDisposed = false;
const withdrawOpen = shallowRef(false), withdrawing = shallowRef(false), withdrawNote = shallowRef("");
const withdrawTargetKey = shallowRef(""), withdrawError = shallowRef("");
let withdrawAttempt = null;
const closeConfirm = shallowRef(false);
const selectedApprovalViewId = shallowRef("");
const pendingApprovalViewId = shallowRef(null);
const discardExpensesOnly = shallowRef(false);
const opinion = shallowRef("");
const payment = ref({ amount: "", date: "", reference: "", settlementMethod: "personal" });
const paymentProof = shallowRef(null);
const operationKey = shallowRef("");
let operationSignature = "";
const actionError = shallowRef("");
const reviewOverrides = reactive({});
const reviewBusy = shallowRef("");
const reviewErrors = reactive({});
const bulkReviewMessage = shallowRef("");
const bulkReviewError = shallowRef(false);
const bulkReviewProgress = shallowRef(null);
let bulkReviewAttempt = null;
let reviewGeneration = 0;
watch(() => [props.claim?.recordId, props.claim?.revision, props.claim?.submissionRound, props.claim?.currentNodeId], () => {
  reviewGeneration += 1;
  for (const key of Object.keys(reviewOverrides)) delete reviewOverrides[key];
  for (const key of Object.keys(reviewErrors)) delete reviewErrors[key];
  reviewBusy.value = "";
  bulkReviewMessage.value = "";
  bulkReviewError.value = false;
  bulkReviewProgress.value = null;
  bulkReviewAttempt = null;
});

function itemReview(item) { return reviewOverrides[item.id] || item.review || { reviewed: false, version: 0 }; }
async function setItemReview(item, reviewed) {
  if (!isPendingApproval.value || itemControlsBusy.value || !approvalEditsSaved()) return false;
  if (props.claim?.itemReviewSupported !== true) {
    reviewErrors[item.id] = "已阅功能预览中，正式启用后可保存。";
    return false;
  }
  const generation = reviewGeneration;
  reviewBusy.value = String(item.id);
  bulkReviewMessage.value = "";
  try {
    return await persistItemReview(item, reviewed, generation);
  } finally {
    if (generation === reviewGeneration) reviewBusy.value = "";
  }
}

async function persistItemReview(item, reviewed, generation) {
  if (generation !== reviewGeneration || !isPendingApproval.value) return false;
  delete reviewErrors[item.id];
  try {
    const result = await apiPost(`/api/maijie-expense/approvals/${props.claim.recordId}/items/${item.id}/review`, {
      reviewed, revision: props.claim.revision, nodeId: props.claim.currentNodeId,
      submissionRound: props.claim.submissionRound, itemVersion: item.reviewItemVersion,
      reviewVersion: itemReview(item).version || 0, operationKey: crypto.randomUUID(),
    });
    if (generation !== reviewGeneration) return false;
    if (!result?.ok || String(result.itemId) !== String(item.id) || typeof result.review?.reviewed !== "boolean") throw new Error("已阅状态保存失败，请重新打开单据核对。");
    reviewOverrides[item.id] = result.review;
    return result.review.reviewed === reviewed;
  } catch (error) {
    if (generation === reviewGeneration) reviewErrors[item.id] = error.message || "已阅状态保存失败，请重试。";
    return false;
  }
}

const bulkReviewCandidates = computed(() => (props.claim?.items || []).flatMap((item, index) =>
  !itemReview(item).reviewed && !markedNote(index) ? [{ item, index }] : []));

async function setAllItemsReviewed() {
  if (!isPendingApproval.value || itemControlsBusy.value || !approvalEditsSaved()) return;
  bulkReviewMessage.value = "";
  bulkReviewError.value = false;
  if (props.claim?.itemReviewBatchSupported !== true) {
    bulkReviewError.value = true;
    bulkReviewMessage.value = "批量已阅需发布配套后端后启用。";
    return;
  }
  const candidates = [...bulkReviewCandidates.value];
  if (!candidates.length) return;
  const generation = reviewGeneration;
  const skipped = (props.claim?.items || []).filter((_item, index) => markedNote(index)).length;
  const payload = {
    reviewed: true, revision: props.claim.revision, nodeId: props.claim.currentNodeId,
    submissionRound: props.claim.submissionRound,
    items: candidates.map(({ item }) => ({ itemId: String(item.id), itemVersion: item.reviewItemVersion,
      reviewVersion: itemReview(item).version || 0 })),
  };
  const signature = JSON.stringify(payload);
  // Retain the operation key for an unchanged retry after an uncertain network response.
  if (bulkReviewAttempt?.signature !== signature) bulkReviewAttempt = { signature, key: crypto.randomUUID() };
  reviewBusy.value = "all";
  bulkReviewProgress.value = { total: candidates.length };
  try {
    const result = await apiPost(`/api/maijie-expense/approvals/${props.claim.recordId}/items/review-batch`, {
      ...payload, operationKey: bulkReviewAttempt.key,
    });
    if (generation !== reviewGeneration) return;
    const expectedIds = new Set(payload.items.map(item => item.itemId));
    if (!result?.ok || !Array.isArray(result.items) || result.items.length !== expectedIds.size
      || result.items.some(row => !expectedIds.delete(String(row.itemId)) || typeof row.review?.reviewed !== "boolean")) {
      throw new Error("批量保存结果未确认，请重试或重新打开单据核对。");
    }
    for (const row of result.items) {
      reviewOverrides[row.itemId] = row.review;
      delete reviewErrors[row.itemId];
    }
    bulkReviewAttempt = null;
    const completed = result.items.filter(row => row.review.reviewed).length;
    bulkReviewError.value = completed !== candidates.length;
    bulkReviewMessage.value = completed !== candidates.length
      ? "部分已阅状态已被其他操作更新，请重新核对。"
      : `已批量标记 ${completed} 条费用已阅。${skipped ? `已跳过 ${skipped} 条标记问题的费用。` : '本单全部费用已阅。'}`;
  } catch (error) {
    if (generation !== reviewGeneration) return;
    bulkReviewError.value = true;
    bulkReviewMessage.value = error.message || "批量保存结果未确认，请重试或重新打开单据核对。";
  } finally {
    if (generation === reviewGeneration) {
      reviewBusy.value = "";
      bulkReviewProgress.value = null;
    }
  }
}
const returnModalOpen = shallowRef(false);
const returnAttempted = shallowRef(false);
const returnOpinionMissing = computed(() => returnAttempted.value && !opinion.value.trim());
const selectedReturnIssue = shallowRef(null);
const returnReason = shallowRef("");
const returnIssueNotes = reactive({});
const deciding = shallowRef(false);
const previewFiles = shallowRef(null);
const viewedItemIndex = shallowRef(null);
const editedItemIndex = shallowRef(null);
const matterGroupItemId = shallowRef(null);
const editRecognizing = shallowRef(false);
const closeItemAfterDiscard = shallowRef(false);
const { recognizeInvoice } = useInvoiceOcr();
function amendedClaim(claim) {
  checklist.forEach(row => { row.checked = false; });
  payment.value.amount = claim.amount;
  emit("claim-updated", claim);
}
const viewedItem = computed(() => {
  const item = viewedItemIndex.value === null ? null : props.claim?.items?.[viewedItemIndex.value];
  return item ? readonly(item) : null;
});
function showItemDetail(index, event) {
  if (!detailDesktop.value || viewedItem.value || itemControlsBusy.value || editedItemIndex.value !== null) return;
  if (!props.claim?.items?.[index]) return;
  if (canEditItemFiles.value && !editDirty.value) resetEdits();
  event.currentTarget.focus({ preventScroll: true });
  viewedItemIndex.value = index;
}
const addApproverOpen = shallowRef(false);
const addedApprover = shallowRef("");
const reassigning = shallowRef(false);
const addingApprover = shallowRef(false);
const addApproverError = shallowRef("");
const detailDrawerSizing = { minWidth: 640, viewportRatio: 0.96 };
const drawerViewportWidth = shallowRef(typeof window === "undefined" ? 1100 : window.innerWidth);
// Zero follows the default viewport width; a dragged width is kept until reopening.
const drawerWidth = shallowRef(0);
const drawerVisible = shallowRef(false);
const resizing = shallowRef(false);
const detailTableViewport = useTemplateRef("detailTableViewport");
const detailTableScrollbar = useTemplateRef("detailTableScrollbar");
const detailTableHeading = useTemplateRef("detailTableHeading");
const drawerBody = useTemplateRef("drawerBody");
const detailMainScroll = useTemplateRef("detailMainScroll");
const checklistSection = useTemplateRef("checklistSection");
const checklistFooter = useTemplateRef("checklistFooter");
const claimPrint = useTemplateRef("claimPrint");
const printPreparing = shallowRef(false);
const printError = shallowRef("");
const returnReasonInput = useTemplateRef("returnReasonInput");
const returnModalElement = useTemplateRef("returnModalElement");
const opinionInput = useTemplateRef("opinionInput");
let returnFocusTarget;
let resizeStartX = 0;
let resizeStartWidth = 0;
let tableScrollFrame = 0;

const APPROVAL_CHECKLISTS = {
  approving: {
    items: [
      { id: "truth", label: "业务真实性", note: "事由、人员和业务背景真实完整" },
      { id: "necessity", label: "费用必要性", note: "费用与工作任务直接相关且支出合理" },
      { id: "ownership", label: "部门与项目归属", note: "部门、项目和费用类型选择正确" },
      { id: "budget", label: "预算合理性", note: "预算余额能够覆盖本次报销金额" },
    ],
    opinions: ["业务情况属实", "同意报销"],
  },
  finance: {
    items: [
      { id: "invoice_truth", label: "发票真实性", note: "号码、金额、日期及验真状态一致" },
      { id: "invoice_header", label: "开票信息", note: "购买方名称和税号与公司抬头一致" },
      { id: "expense_standard", label: "费用标准", note: "各项费用及超标准说明已完成核对" },
    ],
    opinions: ["票据核验无误", "符合报销标准"],
  },
  payment: {
    items: [
      { id: "prior_approvals", label: "前序审批", note: "业务审批和财务审核均已完成" },
      { id: "payment_amount", label: "付款金额", note: "付款金额与最终核定金额一致" },
      { id: "payment_risk", label: "付款风险", note: "不存在重复付款或其他异常风险" },
    ],
    opinions: ["付款金额无误", "同意付款"],
  },
};
const checklist = reactive([]);
const detailDesktop = shallowRef(false);
const switchableApprovalNodes = computed(() => approvalViewNodes(props.claim));
const canSwitchApprovalView = computed(() => detailDesktop.value && props.approvalMode && switchableApprovalNodes.value.length > 0);
const approvalNodeView = computed(() => resolveApprovalNodeView(props.claim, canSwitchApprovalView.value ? selectedApprovalViewId.value : ""));
const previewingApprovalNode = computed(() => canSwitchApprovalView.value && approvalNodeView.value.preview);
const displayedApprovalNodeId = computed(() => approvalNodeView.value.node?.id || props.claim?.currentNodeId);
const financeReviewGrouped = computed(() => detailDesktop.value && props.approvalMode && approvalNodeView.value.financeGrouped);
const expenseDetailsSection = useTemplateRef("expenseDetailsSection");
const financeGroupOpen = shallowRef(false);
const needsPaymentDetails = computed(() => props.claim?.status === "payment" && props.claim.paymentProofRequired !== false);
const isPendingApproval = computed(() => !previewingApprovalNode.value && props.approvalMode && !props.readonlyApproval && props.claim?.canApprove === true && !props.claim?.alreadyHandledByMe && ["approving", "finance", "payment"].includes(props.claim?.status));
const detailHeaderContext = computed(() => {
  if (previewingApprovalNode.value) return `${approvalNodeView.value.node.label} · ${canAmendContent.value ? '管理员编辑' : '只读查看'}`;
  if (props.approvalMode) return [props.claim?.currentNode, isPendingApproval.value ? "待处理" : "查看记录"].filter(Boolean).join(" · ");
  return props.readonlyApproval ? "抄送给我 · 单据详情" : "我的单据 · 单据详情";
});
const canAmendContent = computed(() => props.approvalMode && !props.readonlyApproval && approvalNodeView.value.editable);
const canEditExpenseItems = computed(() => detailDesktop.value && canAmendContent.value && !basicDirty.value);
const {
  items: expenseDraftItems, dirty: editDirty, saving: editSaving, error: editError, message: editMessage,
  required: editRequired, progress: editProgress, supported: editSupported, stale: editStale,
  categories: editCategories, loading: editLoading, configError: editConfigError, configRequired: editConfigRequired,
  loadCategories, recalculate: recalculateDraft, taxItem: draftTaxItem,
  reset: resetEdits, save: saveEdits, groups: draftMatterGroups, addMatterGroup, groupSaveBlocked, financeSaveBlocked, financeSaveError,
} = useApprovalItemDrafts(toRef(props, "claim"), canEditExpenseItems, amendedClaim, subjectDefaults, informationDirectory,
  computed(() => activeItemField.value?.key || bulkField.value || (viewedItem.value ? "files" : null)));
const bulkDeletion = useApprovalBulkDeletion(toRef(props, 'claim'),
  computed(() => canEditExpenseItems.value && !editDirty.value && !basicDirty.value && !editStale.value), async next => {
    const notes = returnIssueOptions.value.map(issue => ({ ...issue, note: returnIssueNotes[issue.id] })).filter(issue => issue.note);
    amendedClaim(next);
    await nextTick();
    Object.keys(returnIssueNotes).forEach(key => delete returnIssueNotes[key]);
    for (const issue of returnIssueOptions.value) {
      const saved = notes.find(note => issue.kind === 'item' ? note.kind === 'item' && String(note.itemId) === String(issue.itemId) : note.id === issue.id);
      if (saved) returnIssueNotes[issue.id] = saved.note;
    }
  });
const { open: bulkDeleteOpen, busy: bulkDeleteBusy, error: bulkDeleteError, total: bulkDeleteTotal, done: bulkDeleteDone } = bulkDeletion;
watch(bulkDeletion.message, value => { if (value) editMessage.value = value; });
const activeItemDraft = computed({
  get: () => expenseDraftItems.value.find(row => String(row.id) === activeItemField.value?.id),
  set: value => replaceItemDraft(activeItemField.value.id, value),
});
const canEditItemFiles = computed(() => canEditExpenseItems.value && editSupported.value && !editStale.value && !activeItemField.value);
const itemFilesDirty = computed(() => Boolean(viewedItem.value && !activeItemField.value && editDirty.value));
const viewedItemModel = computed({
  get: () => canEditItemFiles.value || itemFilesDirty.value
    ? expenseDraftItems.value.find(item => String(item.id) === String(viewedItem.value?.id)) || viewedItem.value
    : viewedItem.value,
  set: item => {
    if (canEditItemFiles.value && viewedItem.value) {
      const id = String(viewedItem.value.id);
      const previous = expenseDraftItems.value.find(row => String(row.id) === id) || viewedItem.value;
      const keys = [...receiptEditFields, "receiptFiles", "supplementFiles", "routeFiles"];
      replaceItemDraft(id, { ...previous, ...Object.fromEntries(keys.filter(key => key in item).map(key => [key, item[key]])) });
    }
  },
});

async function validateApprovalReceiptUpload(additions, existing) {
  if (additions.some(file => file.size > 20 * 1024 * 1024)) return "单个文件不超过 20MB。";
  const draft = viewedItemModel.value;
  if (!draft || !canEditItemFiles.value || editBusy.value) return "请等待当前操作完成后重新上传。";
  const receipts = [...existing, ...additions].filter(entry => entry.available !== false && isInvoiceOcrFile(entry));
  if (receipts.length <= 1) return "";
  const isCurrent = () => viewedItemModel.value === draft && canEditItemFiles.value;
  editRecognizing.value = true;
  try {
    const batch = await inspectInvoiceBatch(receipts, async entry => recognizeInvoice(await readInvoiceReceipt(entry)), { isCurrent });
    return batch?.error ?? "费用已变化，请重新上传票据。";
  } finally {
    editRecognizing.value = false;
  }
}

async function recognizeApprovalReceipt(entry) {
  const draft = viewedItemModel.value;
  if (!draft?.receiptFiles?.includes(entry)
    || entry.available === false || !isInvoiceOcrFile(entry) || !canEditItemFiles.value || editBusy.value) return;
  const isCurrent = () => viewedItemModel.value === draft && canEditItemFiles.value;
  editRecognizing.value = true;
  editError.value = "";
  try {
    const result = await recognizeInvoice(await readInvoiceReceipt(entry));
    if (!isCurrent()) return;
    const recognized = mergeReplacementInvoice(draft, result, expenseDraftItems.value, { invoiceTaxRules: true });
    viewedItemModel.value = { ...draft, ...Object.fromEntries(receiptEditFields.map(key => [key, recognized[key]])) };
  } catch (reason) {
    if (isCurrent()) editError.value = reason.message || "识别失败，请重新识别或更换原始票据。";
  } finally {
    editRecognizing.value = false;
  }
}

function updateDraftNumber(item, field, input) {
  const previousAmount = item.amount;
  item[field] = input.value === "" ? "" : input.valueAsNumber;
  if (field === "amount") syncFullExpenseBearer(item, previousAmount);
  nextTick(() => recalculateDraft(item));
}

function canEditItemField(item, column) {
  return canEditExpenseItems.value && !column.readonly && !["receipts", "attachments"].includes(column.key)
    && (!column.money || canEditExpenseFinanceAmount(item, column.key))
    && !(column.key === "accountingBearers" && !isDepartmentExpense(item))
    && !(column.key === "project" && item.expenseAttribution !== "project");
}
function beginItemField(item, index, column) {
  if (!canEditItemField(item, column) || itemControlsBusy.value || editDirty.value || basicFieldOpen.value || editStale.value) return;
  resetEdits();
  const key = item.requiresInvoice === false && column.money ? "amount" : column.key;
  activeItemField.value = { id: String(item.id), index, key, label: column.label, required: column.required || ["description", "date", "amount", "category", "accountingDepartment", "accountingBearers", "project"].includes(column.key) };
  if (key === "accountingBearers" && activeItemDraft.value && !hasExpenseBearers(activeItemDraft.value) && defaultDepartmentBearer.value) {
    selectExpenseOwnership(activeItemDraft.value, "department", defaultDepartmentBearer.value);
  }
}
function cancelItemField() {
  if (editSaving.value) return;
  resetEdits(); activeItemField.value = null;
}
function selectIndependentSubject(subject) {
  const original = props.claim.items.find(item => String(item.id) === activeItemField.value.id);
  activeItemDraft.value.category = original.category;
  activeItemDraft.value.accountingSubject = subject;
}
async function saveItemField() {
  if (!activeItemField.value || editSaveDisabled.value) return;
  await saveEdits(activeItemField.value.id, activeItemField.value.key);
  if (!editDirty.value) activeItemField.value = null;
}
const itemDrafts = computed(() => canEditExpenseItems.value ? Object.fromEntries(expenseDraftItems.value.map(item => [String(item.id), item])) : {});
function replaceItemDraft(id, value) {
  const index = expenseDraftItems.value.findIndex(item => String(item.id) === String(id));
  if (index >= 0) expenseDraftItems.value[index] = value;
}
const expenseMatterGroups = computed(() => canEditExpenseItems.value ? draftMatterGroups.value : props.claim?.matterGroups || []);
function openMatterGroup(item) {
  if (canEditExpenseItems.value && !itemControlsBusy.value && !editStale.value && item && expenseMatterGroups.value.length < 50) {
    matterGroupItemId.value = String(item.id);
  }
}
function confirmMatterGroup(name) {
  if (!matterGroupItemId.value || itemControlsBusy.value) return;
  if (addMatterGroup(name, matterGroupItemId.value)) {
    matterGroupFilter.value = "";
    matterGroupItemId.value = null;
  }
}
const editBusy = computed(() => editSaving.value || editRecognizing.value);
const itemControlsBusy = computed(() => withdrawing.value || basicSaving.value || deleteSaving.value || bulkDeleteBusy.value || editBusy.value || deciding.value || addingApprover.value || Boolean(reviewBusy.value));
const editSaveDisabled = computed(() => !canEditExpenseItems.value || !editDirty.value || !editSupported.value
  || activeItemField.value?.key === "accountingBearers" && Boolean(expenseBearerAllocationError(activeItemDraft.value))
  || itemControlsBusy.value || editConfigRequired.value && (editLoading.value || Boolean(editConfigError.value)) || editStale.value || groupSaveBlocked.value || financeSaveBlocked.value);
watch(canEditExpenseItems, (enabled) => {
  if (!enabled) {
    editedItemIndex.value = null;
    matterGroupItemId.value = null;
  }
});
async function saveViewedItemFiles() {
  if (!itemFilesDirty.value || !canEditItemFiles.value || editSaveDisabled.value) return;
  await saveEdits(String(viewedItem.value.id), "files");
}

function beforeViewedItemClose() {
  if (deleteTarget.value) return false;
  if (!itemFilesDirty.value) return true;
  requestDiscardExpenses(true);
  return false;
}
function deletionBlocked() {
  if (!canEditExpenseItems.value || editStale.value) return "单据或编辑权限已变化，请重新打开单据核对。";
  if (editDirty.value || basicDirty.value) return "请先保存或放弃当前修改，再删除费用。";
  if (props.claim?.approvalItemDeleteSupported !== true) return "删除费用功能尚未启用，请更新服务后重试。";
  if (props.claim.items.length <= 1) return "报销单至少需要保留一条费用，不能删除最后一条费用。";
  return "";
}
function requestDeleteItem() {
  if (!canEditExpenseItems.value || !viewedItem.value || itemControlsBusy.value || editDirty.value || activeItemField.value || basicFieldOpen.value) return;
  const claim = props.claim, item = viewedItem.value;
  deleteTarget.value = { claimId: claim.recordId, itemId: String(item.id), position: viewedItemIndex.value + 1,
    revision: claim.revision, nodeId: claim.currentNodeId, submissionRound: claim.submissionRound,
    itemVersion: item.reviewItemVersion, operationKey: crypto.randomUUID() };
  deleteError.value = deletionBlocked();
}
function cancelDeleteItem() {
  if (deleteSaving.value) return;
  deleteTarget.value = null; deleteError.value = "";
}
async function confirmDeleteItem() {
  const target = deleteTarget.value;
  if (!target || itemControlsBusy.value) return;
  deleteError.value = deletionBlocked();
  if (deleteError.value) return;
  const current = props.claim;
  if (current.recordId !== target.claimId || current.revision !== target.revision || current.currentNodeId !== target.nodeId
    || current.submissionRound !== target.submissionRound
    || current.items.find(item => String(item.id) === target.itemId)?.reviewItemVersion !== target.itemVersion) {
    deleteError.value = "费用或审批节点已变化，本次未删除，请重新打开单据核对。"; return;
  }
  const notes = returnIssueOptions.value.map(issue => ({ ...issue, note: returnIssueNotes[issue.id] })).filter(issue => issue.note);
  deleteSaving.value = true; deleteError.value = "";
  try {
    const { claimId, itemId, position, ...payload } = target;
    const result = await apiPost(`/api/maijie-expense/approvals/${claimId}/items/${itemId}/delete`, payload);
    if (deleteDisposed || deleteTarget.value !== target || props.claim?.recordId !== claimId) return;
    if (!result?.ok || result.item?.recordId !== claimId || !Array.isArray(result.item.items)
      || result.item.items.some(item => String(item.id) === itemId) || !(result.item.revision > target.revision)) {
      throw new Error("删除结果尚未确认，请重试或重新打开单据核对。");
    }
    viewedItemIndex.value = null; deleteTarget.value = null;
    amendedClaim(result.item);
    await nextTick();
    Object.keys(returnIssueNotes).forEach(key => delete returnIssueNotes[key]);
    for (const issue of returnIssueOptions.value) {
      const saved = notes.find(note => issue.kind === "item" ? note.kind === "item" && String(note.itemId) === String(issue.itemId) : note.id === issue.id);
      if (saved) returnIssueNotes[issue.id] = saved.note;
    }
    editMessage.value = "费用已删除，金额已重新汇总。";
  } catch (reason) {
    if (!deleteDisposed && deleteTarget.value === target) deleteError.value = reason.message || "删除失败，请重试。";
  } finally {
    if (!deleteDisposed) deleteSaving.value = false;
  }
}
watch(itemControlsBusy, value => emit("busy-change", value), { flush: "sync" });
const defaultDepartmentBearer = computed(() => {
  const applicant = props.approverPeople.find(person => person.id === String(props.claim?.applicantId || ""));
  const id = props.claim?.departmentId || applicant?.departmentId || expenseDepartmentId(accountingDepartments.value, props.claim?.department);
  return defaultExpenseBearer(accountingDepartments.value, props.approverPeople, String(id));
});
const applicantDepartmentManager = computed(() => {
  const department = props.claim?.department;
  if (!department) return "";
  const departments = flattenExpenseDepartments(props.organizationDepartments);
  const applicant = props.approverPeople.find(person => person.id === String(props.claim?.applicantId || ""));
  const id = expenseDepartmentId(departments, department, applicant?.departmentId, props.claim?.bearerDepartmentId);
  return expenseDepartmentManager(departments, props.approverPeople, id)?.name || "";
});
const projectSearchKey = computed(() => String(props.claim?.recordId || props.claim?.id || ""));
const detailScrollBoundary = computed(() => detailDesktop.value ? detailMainScroll.value : drawerBody.value);
useExpenseTableHeading(detailTableViewport, detailTableHeading, detailScrollBoundary, computed(() => props.approvalMode));
// Keep column widths, the scroll track and the fixed-column offset in one place.
const desktopDetailColumns = [
  ...EXPENSE_ITEM_COLUMNS.map(column => column.key === "category" ? { ...column, width: 104 } : column),
  { key: "review", width: 96, fixed: true }, { key: "actions", width: 84, fixed: true },
];
const approvalTextWidths = { accountingSubject: 170, project: 145 };
const approvalMoneyColumns = EXPENSE_FINANCE_COLUMNS.filter(column => column.money);
const approvalFinanceColumns = computed(() => [
  ...EXPENSE_FINANCE_COLUMNS,
  ...EXPENSE_FILE_COLUMNS.map(column => column.key === "receipts"
    ? { ...column, required: (props.claim?.items || []).some(item => invoiceReceiptRequired({ ...item, cashSubject: item.cashSubject || props.claim?.cashSubject })) }
    : column),
]);
const approvalBearerColumn = EXPENSE_FINANCE_COLUMNS.find(column => column.key === "accountingBearers");
const approvalDetailColumns = computed(() => {
  const items = (props.claim?.items || []).map(saved => itemDrafts.value[saved.id] || saved);
  const amountWidth = key => items.reduce((width, item) => Math.max(width, approvalMoneyLabel(item, key).length * 8 + 13),
    Math.max(72, formatCurrency(filteredExpenseTotals.value[key]).length * 8 + 13));
  const alignedAmountWidth = Math.max(amountWidth("amount"), amountWidth("originalInvoiceAmount"));
  const widths = { ...approvalTextWidths, amount: alignedAmountWidth, originalInvoiceAmount: alignedAmountWidth };
  return [
    ...(bulkActive.value && canEditExpenseItems.value ? [EXPENSE_SELECTION_COLUMN] : []),
    ...approvalFinanceColumns.value.map(column => ({
      ...column,
      width: ["accountingDepartment", "accountingBearers"].includes(column.key) ? expenseOwnershipColumnWidth(items, props.approverPeople, column.width)
        : widths[column.key] ?? (column.money ? amountWidth(column.key) : column.width),
    })),
    { key: "review", width: 86, fixed: true },
    { ...EXPENSE_DETAILS_COLUMN, width: 84 },
  ];
});
const mobileDetailColumns = [220, 120, 140, 190, 140, 120, 150, 100].map((width, key) => ({ key, width }));
const approvalDepartmentWidth = computed(() => approvalDetailColumns.value.find(column => column.key === "accountingDepartment").width);
const detailColumns = computed(() => detailDesktop.value && props.approvalMode ? approvalDetailColumns.value
  : detailDesktop.value ? desktopDetailColumns : mobileDetailColumns);
const detailTableWidth = computed(() => detailColumns.value.reduce((sum, column) => sum + column.width, 0));
const detailTableStyle = computed(() => ({
  minWidth: `${detailTableWidth.value}px`,
  "--expense-detail-action-width": `${detailColumns.value.at(-1).width}px`,
}));
function accountingSubjectLabel(item) {
  return expenseAccountingSubject(item, subjectDefaults.value) || "未填写";
}
function changeApprovalAmount(item, key, event) {
  item.approvalAmounts ||= {};
  item.approvalAmounts[EXPENSE_APPROVAL_MONEY_FIELDS[key]] = event.target.value === "" ? "" : event.target.valueAsNumber;
}
function itemAccountingDepartment(item) {
  return accountingDepartmentFor(item, accountingDepartments.value, props.approverPeople, props.claim?.department, props.claim?.departmentId);
}
function accountingDepartmentLabel(item) {
  return formatAccountingDepartment(itemAccountingDepartment(item), item.expenseAttribution) || "—";
}
function engineeringProjectLabel(item) {
  return item.expenseAttribution === "project" ? item.projectName || item.projectId || "未填写" : "—";
}
const matterGroupFilter = shallowRef("");
// Finance/payment summaries have no matter filter; ignore other nodes' filters.
const activeMatterGroupFilter = computed(() => financeReviewGrouped.value ? "" : matterGroupFilter.value);
const matterGroupOptions = computed(() => [...expenseMatterGroups.value.map(group => ({ value: group.id, label: group.name })), { value: "unassigned", label: "未分组" }]);
const expenseCategoryFilter = shallowRef("");
const expenseAttributionFilter = shallowRef("");
const accountingSubjectFilter = shallowRef("");
const expenseAttributionOptions = [...EXPENSE_ATTRIBUTION_OPTIONS, { value: "unassigned", label: "未填写" }];
function expenseAttributionSummary(item) {
  if (detailDesktop.value && isDepartmentExpense(item)) return expenseOwnershipLabel(item, props.approverPeople) || "未填写";
  if (item.expenseAttribution === "after_sales") return accountingDepartmentLabel(item);
  if (item.expenseAttribution === "department") return departmentExpenseLabel(props.claim?.department, applicantDepartmentManager.value);
  if (item.expenseAttribution === "project" && !item.projectName) return "项目费用 · 未填写项目";
  return expenseAttributionLabel(item) || "未填写";
}
const hasExpenseFilter = computed(() => Boolean(activeMatterGroupFilter.value || expenseCategoryFilter.value
  || (props.approvalMode ? accountingSubjectFilter.value : expenseAttributionFilter.value)));
const expenseDateSort = shallowRef("none");
let detailDesktopMedia;
function updateDetailDesktop() {
  detailDesktop.value = detailDesktopMedia.matches;
  if (!detailDesktop.value && viewedItemIndex.value !== null) {
    previewFiles.value = null;
    viewedItemIndex.value = null;
  }
}
const expenseEntries = computed(() => {
  const items = canEditExpenseItems.value ? expenseDraftItems.value : props.claim?.items || [];
  return items.map((item, index) => ({
    item, index, matterGroup: matterGroupFor(expenseMatterGroups.value, item),
  }));
});
const expenseCategoryOptions = computed(() => expenseCategoryOptionsFor(expenseEntries.value.map(({ item }) => item)));
const accountingSubjectFilterOptions = computed(() => expenseAccountingSubjectOptionsFor(
  expenseEntries.value.map(({ item }) => accountingSubjectLabel(item)),
));
const visibleExpenseEntries = computed(() => {
  if (!detailDesktop.value) return expenseEntries.value;
  const entries = expenseEntries.value.filter(({ item }) =>
    (!activeMatterGroupFilter.value || (item.matterGroupId || "unassigned") === activeMatterGroupFilter.value)
    && (!expenseCategoryFilter.value || expenseCategoryFilterKey(item.category) === expenseCategoryFilter.value)
    && (props.approvalMode
      ? !accountingSubjectFilter.value || expenseAccountingSubjectFilterKey(accountingSubjectLabel(item)) === accountingSubjectFilter.value
      : !expenseAttributionFilter.value || (item.expenseAttribution || "unassigned") === expenseAttributionFilter.value));
  return sortExpenseEntries(entries, expenseDateSort.value, expenseMatterGroups.value);
});
const filteredExpenseTotals = computed(() => expenseFinanceTotals(visibleExpenseEntries.value.map(({ item }) => item)));
const { page: detailPage, pages: detailPages, rows: pagedExpenseItems, setPage: setDetailPage } = useExpensePagination(visibleExpenseEntries, {
  resetSources: [() => props.claim?.recordId ?? props.claim?.id, matterGroupFilter, expenseCategoryFilter, expenseAttributionFilter, accountingSubjectFilter, expenseDateSort, detailDesktop],
});
const detailRows = computed(() => pagedExpenseItems.value.map(row => ({
  ...row, allocationGroups: detailDesktop.value && props.approvalMode ? expenseDepartmentAllocations(row.item, props.approverPeople) : [],
})));
const bulk = useExpenseBulkSelection(expenseDraftItems, pagedExpenseItems, () => props.claim?.recordId ?? props.claim?.id);
const { active: bulkActive, selected: bulkSelected, hiddenCount: bulkHiddenCount, allPageSelected: bulkAllPage, somePageSelected: bulkSomePage } = bulk;
const bulkDisabled = computed(() => financeReviewGrouped.value || !canEditExpenseItems.value || itemControlsBusy.value || basicFieldOpen.value || basicDirty.value
  || Boolean(activeItemField.value || viewedItem.value) || editDirty.value || !editSupported.value || editStale.value || editLoading.value || Boolean(editConfigError.value));
function toggleBulk() {
  if (bulkDisabled.value || bulkField.value) return;
  if (bulkActive.value) bulk.finish(); else bulkActive.value = true;
}
function openBulkField(field) {
  if (bulkDisabled.value || !bulkSelected.value.length) return;
  resetEdits(); bulkDialogDirty.value = false; bulkApplied.value = false; bulkField.value = field;
}
function requestBulkDelete() {
  if (bulkDisabled.value || bulkField.value || !bulkSelected.value.length) return;
  bulkDeletion.start(bulkSelected.value);
}
function closeBulkField() {
  if (editSaving.value) return;
  if (bulkApplied.value && editDirty.value) resetEdits();
  bulkField.value = ''; bulkDialogDirty.value = false; bulkApplied.value = false;
}
async function saveBulkField(value) {
  if (!bulkField.value || !canEditExpenseItems.value || itemControlsBusy.value || editStale.value) return;
  if (!bulkApplied.value) {
    if (bulkField.value === 'matterGroup' && value.newMatterGroup?.id === value.matterGroupId) {
      if (!addMatterGroup(value.newMatterGroup.name, String(bulkSelected.value[0].id))) {
        editError.value = '事项分组无法创建，请核对名称、数量或单据状态后重试。'; return;
      }
      value = { ...value, matterGroupId: draftMatterGroups.value.at(-1).id };
    }
    bulkSelected.value.forEach(item => replaceItemDraft(item.id, applyExpenseBulkEdit(item, bulkField.value, value, defaultDepartmentBearer.value, subjectDefaults.value)));
    bulkApplied.value = true;
  }
  if (!editDirty.value) { editMessage.value = '所选费用已使用该设置，无需修改。'; closeBulkField(); return; }
  await saveEdits(null, bulkField.value);
  if (!editDirty.value && !editError.value) closeBulkField();
}
watch([detailDesktop, financeReviewGrouped], ([desktop, grouped]) => {
  if ((!desktop || grouped) && !bulkField.value) bulk.finish();
});
watch(detailPage, () => {
  if (props.approvalMode && !detailDesktop.value && detailTableViewport.value) {
    detailTableViewport.value.scrollTop = 0;
  }
});

async function changeDetailPage(page) {
  const previousPage = detailPage.value;
  setDetailPage(page);
  if (!props.approvalMode || !detailDesktop.value || detailPage.value === previousPage) return;
  await nextTick();
  // Each page starts at the table in the form's shared vertical scroll area.
  const viewport = detailTableViewport.value;
  viewport?.scrollIntoView({ block: "start", inline: "nearest" });
  viewport?.focus({ preventScroll: true });
}
watch(() => props.claim?.recordId ?? props.claim?.id, () => {
  matterGroupFilter.value = "";
  expenseCategoryFilter.value = "";
  expenseAttributionFilter.value = "";
  accountingSubjectFilter.value = "";
  expenseDateSort.value = "none";
});
watch(accountingSubjectFilterOptions, (options) => {
  if (accountingSubjectFilter.value && !options.some(option => option.value === accountingSubjectFilter.value)) accountingSubjectFilter.value = "";
});
watch(expenseCategoryOptions, (options) => {
  if (expenseCategoryFilter.value && !options.some((option) => option.value === expenseCategoryFilter.value)) expenseCategoryFilter.value = "";
});

const returnDestination = computed(() => props.claim?.returnTarget?.type === "approval" ? props.claim.returnTarget.name : "申请人");
const workflowTimeline = computed(() => {
  const timeline = props.claim?.timeline || [];
  if (!detailDesktop.value || props.claim?.status !== "returned") return timeline;
  // Legacy APIs leave workflowIndex at the sender even though "returned"
  // assigns the document to its applicant. Project that actual receiving step.
  const applicantIndex = timeline.findIndex((node) => node.type === "start" || node.id === "apply");
  if (applicantIndex < 0) return timeline;
  return timeline.map((node, index) => ({ ...node,
    state: index < applicantIndex ? "done" : index === applicantIndex ? "returned" : "waiting",
    ...(index >= applicantIndex ? { actor: "", processedAt: "" } : {}),
  }));
});
const showApprovalFlow = computed(() => props.approvalMode || props.readonlyApproval);
const approvalChecklist = computed(() => APPROVAL_CHECKLISTS[props.claim?.status] || APPROVAL_CHECKLISTS.approving);
const returnIssueOptions = computed(() => {
  if (Array.isArray(props.claim?.returnIssueOptions) && props.claim.returnIssueOptions.length) return props.claim.returnIssueOptions;
  return (props.claim?.items || []).map((item, index) => ({
      id: `item:${index + 1}`,
      kind: "item",
      itemId: String(item.id),
      label: `第${index + 1}条费用明细 · ${item.category || "未填写费用类型"}`,
      description: `${item.date || "未填写日期"} · ${formatCurrency(item.amount)}`,
    }));
});
const markedReturnItems = computed(() => returnIssueOptions.value
  .filter((issue) => String(returnIssueNotes[issue.id] || "").trim())
  .map((issue) => ({ ...issue, note: returnIssueNotes[issue.id].trim() })));
const commentsByNode = computed(() => (props.claim?.comments || []).reduce((groups, comment) => {
  const node = String(comment.role || "审批意见");
  groups.set(node, [...(groups.get(node) || []), comment]);
  return groups;
}, new Map()));
const displayedComments = computed(() => detailDesktop.value ? groupExpenseComments(props.claim?.comments || []) : props.claim?.comments || []);
const previousComments = computed(() => displayedComments.value.filter(comment => comment.submissionRound !== props.claim?.submissionRound));
const checkedCount = computed(() => checklist.filter((item) => item.checked).length);
const allChecked = computed(() => checklist.length > 0 && checkedCount.value === checklist.length);
const checkProgressStyle = computed(() => ({ width: `${(checkedCount.value / checklist.length) * 100}%` }));
const withdrawalSupported = computed(() => props.claim?.withdrawalVersion >= 1);
const withdrawTargets = computed(() => props.claim?.withdrawTargets || (props.claim?.canWithdraw ? [{ key: "applicant", name: "申请人（草稿）", type: "start" }] : []));
const canWithdraw = computed(() => !previewingApprovalNode.value && !props.readonlyApproval && ["approving", "finance", "payment"].includes(props.claim?.status)
  && (props.claim?.canWithdraw === true || !withdrawalSupported.value && props.approvalMode));
const invoiceAmount = computed(() => {
  const items = props.claim?.items || [];
  if (detailDesktop.value) {
    return sumBy(items, item => item.requiresInvoice === false ? 0 : Math.round(Number(item.invoiceAmount) * 100)) / 100;
  }
  return sumBy(items, item => {
    if (props.approvalMode) return item.requiresInvoice === false ? 0 : approvalAmountFor(item, "invoiceAmount");
    return item.invoiceAmount || (item.requiresInvoice === false ? 0 : item.amount);
  });
});
const amountWithoutTaxTotal = computed(() => sumBy(props.claim?.items || [], item => Math.round(Number(approvalAmountFor(item, "amountWithoutTax")) * 100)) / 100);
const deductibleTaxTotal = computed(() => sumBy(props.claim?.items || [], item => Math.round(Number(approvalAmountFor(item, "deductibleTax")) * 100)) / 100);
const pendingDeductionCount = computed(() => (props.claim?.items || []).filter(item => item.deductionStatusCode === "pending").length);
const reviewDirty = computed(() => bulkDialogDirty.value || withdrawOpen.value && Boolean(withdrawNote.value.trim()) || basicDirty.value || editDirty.value || isPendingApproval.value && Boolean(opinion.value.trim() || checklist.some(item => item.checked) || Object.keys(returnIssueNotes).length || (returnModalOpen.value && returnReason.value.trim()) || paymentProof.value || payment.value.reference || addedApprover.value));
watch(reviewDirty, value => emit("dirty-change", value));
const resolvedDrawerWidth = computed(() => clampDrawerWidth(drawerWidth.value || defaultDrawerWidth()));
const drawerStyle = computed(() => ({ width: `${resolvedDrawerWidth.value}px` }));
const drawerMaxWidth = computed(defaultDrawerWidth);
const approvalViewSwitchDisabled = computed(() => itemControlsBusy.value || printPreparing.value || basicFieldOpen.value || activeItemField.value
  || bulkField.value || bulkDeleteOpen.value || deleteTarget.value || viewedItem.value || previewFiles.value || returnModalOpen.value || withdrawOpen.value || closeConfirm.value || personPickerOpen.value);

watch([() => props.claim?.recordId ?? props.claim?.id, () => props.claim?.currentNodeId,
  () => props.claim?.status, () => props.claim?.submissionRound, canSwitchApprovalView], () => {
  selectedApprovalViewId.value = "";
  if (pendingApprovalViewId.value !== null) closeConfirm.value = false;
  pendingApprovalViewId.value = null;
});
watch(switchableApprovalNodes, nodes => {
  if (selectedApprovalViewId.value && !nodes.some(node => node.id === selectedApprovalViewId.value)) selectedApprovalViewId.value = "";
});

function requestApprovalNodeView(nodeId = "") {
  if (!canSwitchApprovalView.value || approvalViewSwitchDisabled.value) return;
  if (nodeId && !switchableApprovalNodes.value.some(node => node.id === nodeId)) return;
  if (nodeId === selectedApprovalViewId.value) return;
  if (nodeId === displayedApprovalNodeId.value && !previewingApprovalNode.value && ["approving", "finance", "payment"].includes(props.claim?.status)) return;
  if (reviewDirty.value) {
    pendingApprovalViewId.value = nodeId;
    discardExpensesOnly.value = false;
    closeConfirm.value = true;
    return;
  }
  applyApprovalNodeView(nodeId);
}

function applyApprovalNodeView(nodeId) {
  selectedApprovalViewId.value = nodeId;
  bulk.finish();
  actionError.value = "";
  nextTick(() => expenseDetailsSection.value?.scrollIntoView({ block: "start" }));
}

function cancelDiscard() {
  closeConfirm.value = false;
  pendingApprovalViewId.value = null;
}

watch(() => `${props.claim?.id || ""}:${props.claim?.status || ""}:${props.claim?.currentNode || ""}`, async () => {
  drawerVisible.value = Boolean(props.claim);
  opinion.value = "";
  payment.value = { amount: props.claim?.amount || "", date: new Date().toLocaleDateString("sv-SE"), reference: "", settlementMethod: "personal" };
  paymentProof.value = null;
  operationKey.value = "";
  actionError.value = "";
  printError.value = "";
  returnModalOpen.value = false;
  returnAttempted.value = false;
  selectedReturnIssue.value = null;
  returnReason.value = "";
  Object.keys(returnIssueNotes).forEach((key) => delete returnIssueNotes[key]);
  deciding.value = false;
  previewFiles.value = null;
  viewedItemIndex.value = null;
  editedItemIndex.value = null;
  matterGroupItemId.value = null;
  addApproverOpen.value = false;
  addedApprover.value = "";
  reassigning.value = false;
  addingApprover.value = false;
  addApproverError.value = "";
  checklist.splice(0, checklist.length, ...approvalChecklist.value.items.map((item) => ({ ...item, checked: false })));
  if (props.claim) drawerWidth.value = 0;
  await nextTick();
  if (detailTableViewport.value) detailTableViewport.value.scrollLeft = 0;
  if (detailTableScrollbar.value) detailTableScrollbar.value.scrollLeft = 0;
}, { immediate: true });

function defaultDrawerWidth() {
  if (drawerViewportWidth.value < 768) return drawerViewportWidth.value;
  return Math.round(drawerViewportWidth.value * detailDrawerSizing.viewportRatio);
}

function clampDrawerWidth(width) {
  if (drawerViewportWidth.value < 768) return drawerViewportWidth.value;
  return Math.min(Math.max(width, detailDrawerSizing.minWidth), defaultDrawerWidth());
}

function updateDrawerViewport() {
  drawerViewportWidth.value = window.innerWidth;
}

function startResize(event) {
  if (window.innerWidth < 768) return;
  event.preventDefault();
  resizing.value = true;
  resizeStartX = event.clientX;
  resizeStartWidth = resolvedDrawerWidth.value;
  document.body.style.cursor = "ew-resize";
  document.body.style.userSelect = "none";
  window.addEventListener("pointermove", resizeDrawer);
  window.addEventListener("pointerup", stopResize, { once: true });
}

function resizeDrawer(event) {
  if (!resizing.value) return;
  drawerWidth.value = clampDrawerWidth(resizeStartWidth + resizeStartX - event.clientX);
}

function stopResize() {
  resizing.value = false;
  document.body.style.cursor = "";
  document.body.style.userSelect = "";
  window.removeEventListener("pointermove", resizeDrawer);
}

function resizeWithKeyboard(event) {
  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  if (event.key === "Home") drawerWidth.value = detailDrawerSizing.minWidth;
  else if (event.key === "End") drawerWidth.value = 0;
  else drawerWidth.value = clampDrawerWidth(resolvedDrawerWidth.value + (event.key === "ArrowLeft" ? 32 : -32));
}

function syncDetailTableScroll(event) {
  const source = event.currentTarget;
  window.cancelAnimationFrame(tableScrollFrame);
  tableScrollFrame = window.requestAnimationFrame(() => {
    tableScrollFrame = 0;
    const target = source === detailTableViewport.value ? detailTableScrollbar.value : detailTableViewport.value;
    if (target && Math.abs(target.scrollLeft - source.scrollLeft) > 0.5) target.scrollLeft = source.scrollLeft;
  });
}

function close() {
  if (financeGroupOpen.value) return;
  if (closeConfirm.value) return;
  if (deleteTarget.value || bulkDeleteOpen.value) return;
  if (withdrawOpen.value) return;
  if (personPickerOpen.value || basicFieldOpen.value || activeItemField.value || bulkField.value) return;
  if (editedItemIndex.value !== null || detailDesktop.value && (viewedItem.value || previewFiles.value)) return;
  if (itemControlsBusy.value) return;
  discardExpensesOnly.value = false;
  if (reviewDirty.value) { closeConfirm.value = true; return; }
  discardReview();
}

function requestDiscardExpenses(closeItem = false) {
  if (itemControlsBusy.value) return;
  closeItemAfterDiscard.value = closeItem;
  discardExpensesOnly.value = true;
  closeConfirm.value = true;
}

function confirmDiscard() {
  if (itemControlsBusy.value) return;
  if (pendingApprovalViewId.value !== null) {
    const nodeId = pendingApprovalViewId.value;
    pendingApprovalViewId.value = null;
    closeConfirm.value = false;
    if (!canSwitchApprovalView.value || nodeId && !switchableApprovalNodes.value.some(node => node.id === nodeId)) return;
    resetEdits();
    opinion.value = "";
    checklist.forEach(item => { item.checked = false; });
    Object.keys(returnIssueNotes).forEach(key => delete returnIssueNotes[key]);
    returnReason.value = "";
    returnAttempted.value = false;
    payment.value = { amount: props.claim?.amount || "", date: new Date().toLocaleDateString("sv-SE"), reference: "", settlementMethod: "personal" };
    paymentProof.value = null;
    addedApprover.value = "";
    addApproverOpen.value = false;
    applyApprovalNodeView(nodeId);
    return;
  }
  if (!discardExpensesOnly.value) { discardReview(); return; }
  resetEdits();
  closeConfirm.value = false;
  discardExpensesOnly.value = false;
  if (closeItemAfterDiscard.value) viewedItemIndex.value = null;
  closeItemAfterDiscard.value = false;
}

function discardReview() {
  if (itemControlsBusy.value) return;
  closeConfirm.value = false;
  emit("dirty-change", false);
  stopResize();
  returnModalOpen.value = false;
  drawerVisible.value = false;
}

function finishClose() {
  if (props.claim) emit("close");
}

async function printClaim(scope = "all") {
  if (printPreparing.value || itemControlsBusy.value || !approvalEditsSaved()) return;
  printError.value = "";
  printPreparing.value = true;
  try {
    await claimPrint.value?.print(scope);
  } catch (error) {
    printError.value = error?.code === "EXPENSE_PRINT_ALLOCATION_INVALID" ? error.message : "打印准备失败，请重试。";
  } finally {
    printPreparing.value = false;
  }
}

function openWithdrawal(targetKey = "") {
  if (!canWithdraw.value || itemControlsBusy.value || !approvalEditsSaved()) return;
  withdrawTargetKey.value = targetKey || withdrawTargets.value[0]?.key || "";
  withdrawNote.value = opinion.value.trim();
  withdrawError.value = ""; withdrawAttempt = null; withdrawOpen.value = true;
}
function closeWithdrawal() {
  if (withdrawing.value) return;
  withdrawOpen.value = false; withdrawNote.value = ""; withdrawError.value = "";
}
function confirmWithdrawal() {
  if (itemControlsBusy.value || !withdrawalSupported.value || !withdrawNote.value.trim()) return;
  const payload = { claimId: props.claim.recordId, note: withdrawNote.value.trim(), targetKey: withdrawTargetKey.value,
    revision: props.claim.revision, nodeId: props.claim.currentNodeId, submissionRound: props.claim.submissionRound };
  const signature = JSON.stringify(payload);
  if (!withdrawAttempt || withdrawAttempt.signature !== signature) withdrawAttempt = { signature, key: crypto.randomUUID() };
  withdrawing.value = true; withdrawError.value = "";
  emit("withdraw", { ...payload, operationKey: withdrawAttempt.key }, result => {
    withdrawing.value = false;
    if (!result?.ok) { withdrawError.value = result?.error || "撤回失败，理由已保留，请重试。"; return; }
    opinion.value = ""; checklist.forEach(row => { row.checked = false; });
    closeWithdrawal();
  });
}

function toggleAll() {
  const next = !allChecked.value;
  checklist.forEach((item) => { item.checked = next; });
}

function setChecklistChecked(id, checked) {
  const item = checklist.find(item => item.id === id);
  if (item) item.checked = checked;
}

function applyQuickOpinion(text) {
  opinion.value = text;
  actionError.value = "";
}

async function openReturnModal(item = null, index = -1) {
  if (!isPendingApproval.value || itemControlsBusy.value) return;
  actionError.value = "";
  const issue = returnIssueOptions.value.find((entry) => entry.itemIndex === index + 1 || entry.id === `item:${index + 1}`) || item;
  if (!issue) return;
  returnFocusTarget = document.activeElement;
  selectedReturnIssue.value = issue;
  returnReason.value = returnIssueNotes[issue.id] || "";
  returnModalOpen.value = true;
  await nextTick();
  returnReasonInput.value?.focus();
}

function closeReturnModal() {
  if (deciding.value || addingApprover.value || reviewBusy.value) return;
  returnModalOpen.value = false;
  actionError.value = "";
  nextTick(() => returnFocusTarget?.focus?.({ preventScroll: true }));
}

function trapReturnFocus(event) {
  const controls = [...(returnModalElement.value?.querySelectorAll('button:not(:disabled), input:not(:disabled), textarea:not(:disabled), [tabindex="0"]') || [])].filter(el => el.getClientRects().length);
  if (!controls.length) { event.preventDefault(); return; }
  const target = event.shiftKey && event.target === controls[0] ? controls.at(-1) : !event.shiftKey && event.target === controls.at(-1) ? controls[0] : null;
  if (target) { event.preventDefault(); target.focus(); }
}

function commentsForNode(label) {
  const comments = (commentsByNode.value.get(label) || []).filter((comment) => comment.submissionRound === undefined || comment.submissionRound === props.claim?.submissionRound);
  return detailDesktop.value ? groupExpenseComments(comments) : comments;
}

function markedNote(index) {
  const issue = returnIssueOptions.value.find((entry) => entry.itemIndex === index + 1 || entry.id === `item:${index + 1}`);
  return issue ? returnIssueNotes[issue.id] : "";
}

function timelineNodeStatus(item) {
  if (detailDesktop.value && item.state === "returned") return "待修改";
  if (detailDesktop.value && item.state === "current" && props.claim?.returnFromNode) return "待重新审批";
  if (item.state === "skipped") return "已跳过";
  if (item.state === "current" && item.mode === "会签" && props.claim?.nodeHint?.startsWith("会签进度")) return props.claim.nodeHint;
  if (item.type === "cc" && item.state === "waiting") return item.owner === "未设置抄送人" ? "未配置抄送人" : "待抄送";
  return { done: "已完成", sent: "已抄送", current: "处理中", returned: "已退回", waiting: "待流转" }[item.state] || "待流转";
}

function timelineNodeMeta(item) {
  if (detailDesktop.value && ["current", "returned"].includes(item.state)) {
    return `${item.owner} · ${item.state === "current" && !props.claim?.returnFromNode ? props.claim?.waitDuration || "处理中" : timelineNodeStatus(item)}`;
  }
  if (detailDesktop.value && item.state === "waiting") return `${item.owner} · ${timelineNodeStatus(item)}`;
  if (item.processedAt) return `${item.actor} · ${formatDateTime(item.processedAt)}`;
  const comments = commentsForNode(item.label);
  const latest = comments[comments.length - 1];
  if (latest) return `${latest.author} · ${formatDateTime(latest.time)}`;
  if (item.label === "报销申请" && props.claim?.submittedAt) return `${item.owner} · ${formatDateTime(props.claim.submittedAt)}`;
  if (item.type === "cc" && item.state === "sent") return `${item.owner} · 等待阅读`;
  if (item.type === "cc" && item.state === "done") return `${item.owner} · 已全部阅读`;
  if (item.state === "current") return `${item.owner} · ${props.claim?.waitDuration || "处理中"}`;
  return `${item.owner} · ${item.state === "done" ? "已完成" : "待流转"}`;
}

async function revealChecklist() {
  const target = detailDesktop.value ? checklistFooter.value : checklistSection.value;
  if (!target) return;
  const section = target.closest("details");
  if (section) section.open = true;
  await nextTick();
  target.scrollIntoView({ behavior: "smooth", block: "start" });
}

function approvalEditsSaved() {
  if (bulkField.value || bulkDeleteOpen.value) { actionError.value = '请先完成或取消批量操作。'; return false; }
  if (basicDirty.value) { actionError.value = "请先保存或放弃基本信息修改。"; return false; }
  if (!editDirty.value) return true;
  actionError.value = "请先保存或放弃费用明细修改。";
  return false;
}

function approve() {
  if (!isPendingApproval.value || itemControlsBusy.value || !approvalEditsSaved()) return;
  for (const [index, item] of (props.claim?.items || []).entries()) {
    const error = expenseBearerAllocationError(item);
    if (error) { actionError.value = `第 ${index + 1} 条费用：${error}`; return; }
  }
  if (needsPaymentDetails.value && (!payment.value.reference || !payment.value.date || Number(payment.value.amount) !== Number(props.claim.amount) || !paymentProof.value)) {
    actionError.value = "请填写与本单一致的付款金额、付款日期、流水号，并上传付款凭证。";
    return;
  }
  if (markedReturnItems.value.length) {
    actionError.value = `已有费用标记问题，请退回${returnDestination.value}处理，或取消问题标记后再通过。`;
    return;
  }
  if (!allChecked.value) {
    actionError.value = "请先完成全部审批核对项。";
    return;
  }
  submitDecision("approve", { claim: props.claim, note: opinion.value.trim(), checklist: checklist.filter((item) => item.checked).map((item) => item.id), payment: needsPaymentDetails.value ? payment.value : undefined, proof: needsPaymentDetails.value ? paymentProof.value : undefined });
}

async function saveReturnIssue() {
  if (itemControlsBusy.value) return;
  if (!selectedReturnIssue.value) {
    actionError.value = "请先选择需要标记问题的费用。";
    return;
  }
  if (!returnReason.value.trim()) {
    actionError.value = "请填写这条费用需要修改的具体问题。";
    return;
  }
  const item = props.claim?.items.find(item => String(item.id) === String(selectedReturnIssue.value.itemId));
  if (item && itemReview(item).reviewed && !(await setItemReview(item, false))) {
    actionError.value = reviewErrors[item.id] || "取消已阅失败，请重试后再保存问题。";
    return;
  }
  returnIssueNotes[selectedReturnIssue.value.id] = returnReason.value.trim();
  closeReturnModal();
}

function removeReturnIssue() {
  if (reviewBusy.value) return;
  if (selectedReturnIssue.value) delete returnIssueNotes[selectedReturnIssue.value.id];
  closeReturnModal();
}

function returnClaim() {
  if (!isPendingApproval.value || itemControlsBusy.value || !approvalEditsSaved()) return;
  returnAttempted.value = true;
  if (returnOpinionMissing.value) {
    const input = Array.isArray(opinionInput.value) ? opinionInput.value[0] : opinionInput.value;
    input?.focus();
    return;
  }
  submitDecision("return", {
    claim: props.claim,
    note: opinion.value.trim(),
    checklist: checklist.filter((item) => item.checked).map((item) => item.id),
    returnItems: markedReturnItems.value,
  });
}

function submitDecision(decision, payload) {
  if (!isPendingApproval.value || itemControlsBusy.value) return;
  if (!approvalEditsSaved()) return;
  deciding.value = true;
  actionError.value = "";
  const signature = JSON.stringify({ decision, note: payload.note, checklist: payload.checklist, returnItems: payload.returnItems, payment: payload.payment, proof: payload.proof ? [payload.proof.name, payload.proof.size, payload.proof.lastModified] : null });
  if (!operationKey.value || signature !== operationSignature) { operationKey.value = crypto.randomUUID?.() || `op-${Date.now()}-${Math.random().toString(16).slice(2)}`; operationSignature = signature; }
  emit(decision, { ...payload, operationKey: operationKey.value }, (result) => {
    deciding.value = false;
    if (!result?.ok) actionError.value = result?.error || "审批操作失败，请重试。";
    else if (decision === "return") returnModalOpen.value = false;
  });
}

async function downloadPaymentProof() {
  try {
    const response = await apiFetchRaw(props.claim.payment.proofUrl);
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a"); link.href = url; link.download = props.claim.payment.proofName; link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (reason) { actionError.value = reason?.message || "付款凭证下载失败"; }
}

function showAttachments(item, selectedFile = null) {
  const files = [...(item.receiptFiles || []), ...(item.routeFiles || []), ...(item.supplementFiles || [])];
  previewFiles.value = { title: `${item.category}附件`, files, selectedFile: selectedFile || files[0] || null };
}
function supportingFiles(item) {
  return [...(item.routeFiles || []), ...(item.supplementFiles || [])];
}
function showApprovalFiles(item, receipts, selectedFile = null) {
  const files = receipts ? item.receiptFiles || [] : supportingFiles(item);
  if (!files.length) return;
  previewFiles.value = { title: `${item.category} · ${receipts ? "电子发票" : "附件"}`, files, selectedFile: selectedFile || files[0] };
}
function previewDetailFile({ item, file }) {
  if (!props.approvalMode) { showAttachments(item, file); return; }
  const isReceipt = item.receiptFiles?.some(receipt => attachmentKey(receipt) === attachmentKey(file));
  showApprovalFiles(item, isReceipt, file);
}

function deductionClass(item) {
  if (item.deductionStatusCode === "deductible") return "bg-emerald-50 text-emerald-700";
  if (item.deductionStatusCode === "pending") return "bg-amber-50 text-amber-700";
  return "bg-slate-100 text-slate-500";
}

function addApprover() {
  if (!isPendingApproval.value || !addedApprover.value || itemControlsBusy.value || !approvalEditsSaved()) return;
  addingApprover.value = true;
  addApproverError.value = "";
  emit("add-approver", { claimId: props.claim.recordId, userId: addedApprover.value, revision: props.claim.revision, nodeId: props.claim.currentNodeId, submissionRound: props.claim.submissionRound, reassign: reassigning.value }, (result) => {
    addingApprover.value = false;
    if (!result?.ok) {
      addApproverError.value = result?.error || "新增审批人失败";
      return;
    }
    addedApprover.value = "";
    addApproverOpen.value = false;
  });
}

onMounted(() => {
  updateDrawerViewport();
  window.addEventListener("resize", updateDrawerViewport);
  detailDesktopMedia = window.matchMedia("(min-width: 768px)");
  updateDetailDesktop();
  detailDesktopMedia.addEventListener("change", updateDetailDesktop);
});

onBeforeUnmount(() => {
  deleteDisposed = true;
  reviewGeneration += 1;
  emit("busy-change", false);
  detailDesktopMedia?.removeEventListener("change", updateDetailDesktop);
  window.removeEventListener("resize", updateDrawerViewport);
  emit("dirty-change", false);
  stopResize();
  window.cancelAnimationFrame(tableScrollFrame);
});
</script>

<template>
  <ExpenseConfirmDialog :open="closeConfirm" @cancel="cancelDiscard" @confirm="confirmDiscard" />
  <ExpenseWithdrawalDialog v-if="withdrawOpen" v-model:note="withdrawNote" v-model:target-key="withdrawTargetKey"
    :targets="withdrawTargets" :busy="withdrawing" :supported="withdrawalSupported" :error="withdrawError"
    @close="closeWithdrawal" @confirm="confirmWithdrawal" />
  <Teleport to="body">
    <Transition name="expense-detail" @after-leave="finishClose">
      <div v-if="claim && drawerVisible" class="expense-detail-mask" v-backdrop-dismiss="close">
        <aside class="expense-detail-drawer" :class="{ 'is-resizing': resizing }" :style="drawerStyle" :inert="financeGroupOpen || closeConfirm || Boolean(bulkField) || bulkDeleteOpen || editedItemIndex !== null || personPickerOpen || basicFieldOpen || activeItemField || returnModalOpen || Boolean(viewedItem) || detailDesktop && Boolean(previewFiles) || undefined" :aria-hidden="financeGroupOpen || editedItemIndex !== null || viewedItem || detailDesktop && previewFiles ? 'true' : undefined" role="dialog" aria-modal="true" aria-labelledby="expense-detail-title" @click.stop>
        <div class="expense-detail-resize-handle" role="separator" aria-label="调整详情宽度" aria-orientation="vertical" :aria-valuenow="Math.round(resolvedDrawerWidth)" :aria-valuemin="detailDrawerSizing.minWidth" :aria-valuemax="drawerMaxWidth" tabindex="0" @pointerdown="startResize" @keydown="resizeWithKeyboard"><span /></div>

        <header class="expense-detail-header" :class="{ 'is-approval-header': approvalMode }">
          <div class="expense-detail-heading">
            <span class="expense-detail-mark" aria-hidden="true" />
            <div class="expense-detail-identity min-w-0">
              <p class="expense-detail-context text-xs font-medium text-slate-400" :title="detailHeaderContext">{{ detailHeaderContext }}</p>
              <div class="expense-detail-title-row mt-1 flex min-w-0 flex-wrap items-center gap-2">
                <h2 id="expense-detail-title" class="truncate text-lg font-bold text-slate-950" :title="claim.reason">{{ claim.reason }}</h2>
                <ExpenseStatusBadge class="expense-detail-status" :status="claim.status" />
              </div>
              <p class="expense-detail-number mt-1 text-xs font-medium text-slate-500" :title="claim.claimNumber">{{ claim.claimNumber }}</p>
            </div>
          </div>
          <div class="flex max-w-full shrink-0 flex-wrap items-center gap-2">
            <ExpensePrintMenu v-if="detailDesktop" :disabled="itemControlsBusy" :busy="printPreparing" @print="printClaim" />
            <button v-else type="button" class="expense-button-secondary expense-detail-header-action" aria-label="打印 / PDF" title="打印 / PDF" :disabled="printPreparing || itemControlsBusy" :aria-busy="printPreparing" @click="printClaim()"><Printer class="h-4 w-4" aria-hidden="true" /><span>{{ printPreparing ? "准备打印…" : "打印 / PDF" }}</span></button>
            <button v-if="canWithdraw" type="button" class="expense-button-warning expense-detail-header-action" aria-label="撤回单据" title="撤回单据" :disabled="itemControlsBusy || editDirty || basicDirty" @click="openWithdrawal()"><Undo2 class="h-4 w-4" aria-hidden="true" /><span>撤回单据</span></button>
            <button type="button" class="expense-icon-button" aria-label="关闭详情" @click="close"><X class="h-4 w-4" /></button>
          </div>
        </header>

        <div ref="drawerBody" class="expense-detail-body">
          <p v-if="printError" class="px-3 py-2 text-xs text-rose-600" role="alert">{{ printError }}</p>
          <section class="expense-detail-section expense-detail-workflow" aria-label="单据状态流转">
            <ol class="expense-detail-workflow-track">
              <li v-for="(item, index) in workflowTimeline" :key="item.id || item.label" class="flex min-w-0 flex-1 items-center" :data-node-id="item.id" :aria-current="detailDesktop && ['current', 'returned'].includes(item.state) ? 'step' : undefined">
                <span class="expense-detail-step" :class="`is-${item.state}`"><Check v-if="item.state === 'done'" class="h-3.5 w-3.5" /><RotateCcw v-else-if="item.state === 'returned'" class="h-3.5 w-3.5" /><Clock3 v-else class="h-3.5 w-3.5" /></span>
                <div class="ml-2 min-w-0"><strong class="block truncate text-xs text-slate-700">{{ item.label }}</strong><small class="text-[11px] text-slate-400">{{ item.owner }}<template v-if="item.mode === '会签' && item.state === 'waiting'"> · 会签</template><template v-if="detailDesktop && ['current', 'returned'].includes(item.state)"> · {{ timelineNodeStatus(item) }}</template></small></div>
                <span v-if="index < workflowTimeline.length - 1" class="mx-3 h-px min-w-4 flex-1 bg-slate-200" />
              </li>
            </ol>
          </section>

          <div class="expense-detail-layout" :class="{ 'is-approval': showApprovalFlow }">
            <section class="expense-detail-summary" :class="{ 'is-approval-summary': approvalMode }" aria-label="报销概览">
                <div class="expense-detail-summary-amounts">
                  <div><span>报销总金额</span><strong>{{ formatCurrency(claim.amount) }}</strong></div>
                  <div v-if="detailDesktop && approvalMode" role="group" aria-label="不含税总金额">
                    <span>不含税总金额</span><strong>{{ formatCurrency(amountWithoutTaxTotal) }}</strong>
                  </div>
                  <div v-if="detailDesktop" role="group" aria-label="可抵扣税额合计">
                    <span>可抵扣税额</span><strong>{{ formatCurrency(deductibleTaxTotal) }}</strong>
                    <small v-if="pendingDeductionCount" class="block text-xs text-amber-700">{{ pendingDeductionCount }} 笔待确认</small>
                  </div>
                  <div v-if="detailDesktop && approvalMode">
                    <span>发票总金额</span><strong>{{ formatCurrency(invoiceAmount) }}</strong>
                  </div>
                </div>
                <div v-if="!approvalMode"><span>单据类型</span><strong>{{ claim.documentType || "普通报销单" }}</strong></div>
                <div><span>提交时间</span><strong>{{ claim.submittedAt ? formatDateTime(claim.submittedAt) : "尚未提交" }}</strong></div>
            </section>

            <main class="expense-detail-main">
              <div ref="detailMainScroll" class="expense-detail-main-scroll space-y-3" :role="detailDesktop ? 'region' : undefined" :aria-label="detailDesktop ? '单据明细内容' : undefined" :tabindex="detailDesktop ? 0 : undefined">
              <section v-if="claim.payment" class="expense-detail-section p-3"><h3 class="text-sm font-semibold">付款记录</h3><p class="mt-2 text-xs text-slate-600">{{ claim.payment.date }} · {{ formatCurrency(claim.payment.amount) }} · {{ claim.payment.actor }}</p><p class="mt-1 text-xs text-slate-600">流水号：{{ claim.payment.reference }}</p><button type="button" class="expense-button-secondary mt-2" @click="downloadPaymentProof">下载付款凭证</button><p v-if="actionError" class="mt-2 text-xs text-rose-600" role="alert">{{ actionError }}</p></section>
              <section v-if="claim.returnItems?.length" class="rounded-md border border-amber-200 bg-amber-50 p-3">
                <div class="flex items-center justify-between gap-2"><h3 class="text-sm font-bold text-amber-900">{{ claim.status === 'returned' ? '待修改项' : '退回待核对' }}</h3><span class="text-xs font-semibold text-amber-700">{{ claim.returnItems.length }} 项</span></div>
                <p v-if="claim.returnFromNode" class="mt-1 text-xs text-amber-800">{{ claim.returnFromNode }}退回至{{ claim.currentNode }}</p>
                <ul class="mt-2 space-y-2 text-xs text-amber-950"><li v-for="item in claim.returnItems" :key="item.id" class="border-t border-amber-200 pt-2 first:border-t-0 first:pt-0"><strong class="block">{{ item.label }}</strong><p class="mt-1 whitespace-pre-wrap break-words leading-5 text-amber-800">{{ item.note || claim.returnNote }}</p></li></ul>
              </section>

              <component :is="showApprovalFlow ? 'details' : 'section'" :key="`basic-${claim.id}`" :open="showApprovalFlow || undefined" class="expense-detail-section expense-basic-info" :class="{ 'expense-detail-collapsible': showApprovalFlow }">
                <component :is="showApprovalFlow ? 'summary' : 'header'" class="expense-detail-section-header expense-detail-inline-heading" :class="{ 'expense-detail-collapse-summary': showApprovalFlow }"><div><h3>{{ showApprovalFlow && !detailDesktop ? "报销基本信息" : "报销基础信息" }}</h3><p>{{ showApprovalFlow ? `提交日期：${claim.date}` : "本次报销的业务归属与申报说明" }}</p></div><ChevronDown v-if="showApprovalFlow" class="expense-detail-collapse-icon h-4 w-4" aria-hidden="true" /></component>
                <p v-if="detailDesktop && canWithdraw && !canAmendContent" class="px-3 py-2 text-xs text-slate-500" role="status">已提交内容为只读，如需修改，请先撤回。</p>
                <div v-if="detailDesktop || basicDirty || basicSaving" v-show="detailDesktop">
                <ExpenseApprovalBasicEditor :claim="claim"
                  :enabled="canAmendContent" :busy="itemControlsBusy" :item-dirty="editDirty" :employees="approverPeople"
                  :directory-loading="directoryLoading" :directory-error="directoryError" @retry-directory="emit('retry-directory')"
                  @dirty-change="basicDirty = $event" @busy-change="basicSaving = $event" @open-change="basicFieldOpen = $event"
                  @saved="amendedClaim" />
                </div>
                <dl v-if="!detailDesktop" :class="detailDesktop ? 'expense-basic-grid expense-basic-readonly' : 'expense-detail-facts'">
                  <div><dt>报销人 / 部门</dt><dd>{{ claim.applicant }} · {{ claim.department || "未分配部门" }}</dd></div>
                  <div class="expense-basic-company"><dt>公司抬头</dt><dd :title="claim.company">{{ claim.company || "未填写" }}</dd></div>
                  <div v-if="detailDesktop" class="expense-basic-recipient"><dt>收款人</dt><dd>{{ expenseRecipientNames(claim) }}</dd></div>
                  <div v-if="detailDesktop && (claim.expenseStartDate || claim.expenseEndDate)"><dt>费用开始日期</dt><dd>{{ claim.expenseStartDate || "待补充" }}</dd></div>
                  <div v-if="detailDesktop && (claim.expenseStartDate || claim.expenseEndDate)"><dt>费用结束日期</dt><dd>{{ claim.expenseEndDate || "待补充" }}</dd></div>
                  <div><dt>出差天数</dt><dd>{{ claim.travelDays || "待补充" }}</dd></div>
                  <template v-if="!detailDesktop">
                    <div><dt>费用承担人</dt><dd>{{ claim.bearer || "待补充" }}</dd></div>
                    <div><dt>承担部门</dt><dd>{{ claim.bearerDepartment || "待补充" }}</dd></div>
                  </template>
                  <div v-else><dt>现金科目</dt><dd>{{ claimCashSubjectLabel(claim) }}</dd></div>
                  <div v-if="!detailDesktop"><dt>收款人</dt><dd>{{ expenseRecipientNames(claim) }}</dd></div>
                  <div class="is-wide expense-basic-long"><dt>报销事由</dt><dd>{{ claim.reason }}</dd></div>
                  <div class="is-wide expense-basic-long"><dt>申报备注</dt><dd>{{ claim.note || "未填写" }}</dd></div>
                </dl>
              </component>

              <component ref="expenseDetailsSection" :is="showApprovalFlow ? 'details' : 'section'" :key="`items-${claim.id}`" :open="showApprovalFlow || undefined" class="expense-detail-section overflow-hidden" :class="{ 'expense-detail-collapsible': showApprovalFlow }">
                <component :is="showApprovalFlow ? 'summary' : 'header'" class="expense-detail-section-header expense-detail-inline-heading" :class="{ 'expense-detail-collapse-summary': showApprovalFlow }"><div><h3>{{ showApprovalFlow ? "费用明细" : "费用与发票明细" }}</h3><ExpenseBulkActions v-if="detailDesktop && canEditExpenseItems && !financeReviewGrouped" :active="bulkActive" :count="bulkSelected.length" :hidden-count="bulkHiddenCount" :disabled="bulkDisabled || !claim.items.length" @toggle="toggleBulk" @delete="requestBulkDelete" @edit="openBulkField" /><p>{{ claim.items.length }} 笔费用 · 发票金额合计 {{ formatCurrency(invoiceAmount) }}<span v-if="detailDesktop && hasExpenseFilter"> · 筛选后 {{ visibleExpenseEntries.length }} 笔</span></p></div><ChevronDown v-if="showApprovalFlow" class="expense-detail-collapse-icon h-4 w-4" aria-hidden="true" /></component>
                <p v-if="(detailDesktop) && (bulkReviewMessage || bulkReviewProgress)" class="border-b border-slate-200 px-3 py-2 text-xs" :class="bulkReviewError ? 'text-rose-600' : 'text-slate-600'" :role="bulkReviewError ? 'alert' : 'status'" aria-label="全部已阅结果">{{ bulkReviewProgress ? `正在批量保存 ${bulkReviewProgress.total} 条费用…` : bulkReviewMessage }}</p>
                <p v-if="editMessage && !activeItemField" role="status" class="border-b border-slate-200 px-3 py-2 text-xs text-slate-500">{{ editMessage }}</p>
                <div v-if="previewingApprovalNode" class="flex flex-wrap items-center justify-between gap-2 border-b border-blue-100 bg-blue-50 px-3 py-2 text-xs text-blue-800" role="status" aria-label="审核界面查看状态">
                  <span>正在查看：{{ approvalNodeView.node.label }}（{{ canAmendContent ? '可编辑' : '只读' }}） · 实际节点：{{ claim.currentNode }}。{{ canAmendContent ? '修改同步到当前单据。' : '显示当前单据数据。' }}</span>
                  <button type="button" class="shrink-0 font-semibold text-blue-700 hover:underline" :disabled="approvalViewSwitchDisabled" @click="requestApprovalNodeView()">返回当前节点</button>
                </div>
                <ExpenseFinanceReviewGroups v-if="financeReviewGrouped" :entries="visibleExpenseEntries" :all-entries="expenseEntries" :scope="`${claim.recordId || claim.id}:${displayedApprovalNodeId}`" :node-label="approvalNodeView.node?.label || claim.currentNode"
                  :cash-subject="claim.cashSubject"
                  :date-sort="expenseDateSort" :scroll-boundary="detailScrollBoundary" :employees="approverPeople"
                  :suspended="Boolean(previewFiles || viewedItem || activeItemField || returnModalOpen || closeConfirm || deleteTarget)" @detail-open-change="financeGroupOpen = $event"
                  :filter-key="JSON.stringify([expenseCategoryFilter, accountingSubjectFilter, expenseDateSort])"
                  :busy="itemControlsBusy" :editable="canEditExpenseItems" :can-edit-item-field="canEditItemField" :edit-disabled="itemControlsBusy || basicDirty || editStale || editDirty"
                  :pending-approval="isPendingApproval" :review-disabled="itemControlsBusy || basicDirty || editDirty"
                  :item-review="itemReview" :problem-note="markedNote" :review-busy="reviewBusy" :review-errors="reviewErrors"
                  @detail="showItemDetail" @edit="beginItemField" @review="setItemReview" @problem="openReturnModal(null, $event)"
                  @preview="previewFiles = $event">
                  <template #heading="{ column }">
                          <div v-if="['matterGroup', 'attribution', 'category', 'accountingSubject'].includes(column.key)" class="expense-detail-category-heading">
                            <span><span v-if="column.required" class="text-rose-500" aria-hidden="true">* </span>{{ column.label }}<span v-if="column.required" class="sr-only">（必填）</span></span>
                            <PlatformTableFilterMenu v-if="column.key === 'matterGroup'" v-model="matterGroupFilter" size="compact" class="font-normal" :options="matterGroupOptions" placeholder="全部" aria-label="筛选事项分组" clear-button-label="清除事项分组筛选" />
                            <PlatformTableFilterMenu v-else-if="column.key === 'attribution'" v-model="expenseAttributionFilter" size="compact" class="font-normal" :options="expenseAttributionOptions" placeholder="全部" aria-label="筛选费用归属" clear-button-label="清除费用归属筛选" />
                            <PlatformTableFilterMenu v-else-if="column.key === 'accountingSubject'" v-model="accountingSubjectFilter" size="compact" class="font-normal" :options="accountingSubjectFilterOptions" menu-width="240" aria-label="筛选财务核算科目" clear-button-label="清除财务核算科目筛选" />
                            <PlatformTableFilterMenu v-else v-model="expenseCategoryFilter" size="compact" class="font-normal" :options="expenseCategoryOptions" placeholder="全部" aria-label="筛选费用分类" clear-button-label="清除费用分类筛选" />
                          </div>
                          <template v-else-if="column.key === 'date'"><ExpenseTableDateSort v-model="expenseDateSort" :label="column.label" :required="column.required" /><span v-if="column.required" class="sr-only">（必填）</span></template>
                          <div v-else-if="approvalMode && column.money" class="expense-detail-money-heading">
                            <span><span v-if="column.required" class="text-rose-500" aria-hidden="true">* </span>{{ column.label }}<span v-if="column.required" class="sr-only">（必填）</span></span>
                            <output class="font-semibold tabular-nums text-slate-900" :aria-label="`${column.label}合计`"
                              :title="`${hasExpenseFilter ? '筛选合计' : '合计'}（${visibleExpenseEntries.length} 笔）`">{{ formatCurrency(filteredExpenseTotals[column.key]) }}</output>
                          </div>
                          <template v-else><span v-if="column.required" class="text-rose-500" aria-hidden="true">* </span>{{ column.label }}<span v-if="column.required" class="sr-only">（必填）</span></template>
                  </template>
                  <template #review-all><button v-if="isPendingApproval" type="button" class="inline-flex items-center gap-1 whitespace-nowrap rounded-md border border-blue-200 bg-white px-1.5 py-1 text-[11px] font-medium text-blue-700 hover:bg-blue-50 disabled:cursor-not-allowed disabled:opacity-50" aria-label="全部已阅"
                    :disabled="itemControlsBusy || basicDirty || editDirty || !bulkReviewCandidates.length" title="批量标记本单所有类型的费用已阅，跳过已标记问题的费用" @click.stop="setAllItemsReviewed"><CheckCheck class="size-3" aria-hidden="true" />{{ bulkReviewProgress ? '保存中…' : '全部已阅' }}</button></template>
                </ExpenseFinanceReviewGroups>
                <div v-else ref="detailTableViewport" class="expense-detail-table-viewport" :class="{ 'has-finance-columns': approvalMode }" :tabindex="detailDesktop ? 0 : undefined" :role="detailDesktop ? 'region' : undefined" :aria-label="detailDesktop ? '费用明细横向浏览' : undefined" @scroll="syncDetailTableScroll">
                  <table ref="detailItemsTable" class="expense-table expense-grid-table expense-detail-items-table table-fixed border-separate border-spacing-0" :class="{ 'expense-approval-table': detailDesktop && approvalMode }" :style="detailTableStyle">
                    <caption class="sr-only">费用与发票明细</caption>
                    <colgroup><col v-for="column in detailColumns" :key="column.key" :style="detailDesktop ? expenseColumnStyle(column, detailColumns, measuredTableWidth) : { width: `${column.width}px` }" /></colgroup>
                    <thead ref="detailTableHeading"><tr class="expense-table-heading-row">
                      <template v-if="detailDesktop">
                        <th v-if="bulkActive && canEditExpenseItems" scope="col"><input type="checkbox" class="accent-blue-600" aria-label="选择本页费用" :checked="bulkAllPage" :indeterminate="bulkSomePage" :disabled="bulkDisabled || !pagedExpenseItems.length" @change="bulk.togglePage($event.target.checked)" /></th>
                        <th v-for="column in (approvalMode ? approvalFinanceColumns : EXPENSE_ITEM_COLUMNS)" :key="column.key" scope="col" :class="{ 'text-right': column.money }" :aria-sort="column.key === 'date' ? expenseDateSort : undefined">
                          <div v-if="['matterGroup', 'attribution', 'category', 'accountingSubject'].includes(column.key)" class="expense-detail-category-heading">
                            <span><span v-if="column.required" class="text-rose-500" aria-hidden="true">* </span>{{ column.label }}</span>
                            <PlatformTableFilterMenu v-if="column.key === 'matterGroup'" v-model="matterGroupFilter" size="compact" class="font-normal" :options="matterGroupOptions" placeholder="全部" aria-label="筛选事项分组" clear-button-label="清除事项分组筛选" />
                            <PlatformTableFilterMenu v-else-if="column.key === 'attribution'" v-model="expenseAttributionFilter" size="compact" class="font-normal" :options="expenseAttributionOptions" placeholder="全部" aria-label="筛选费用归属" clear-button-label="清除费用归属筛选" />
                            <PlatformTableFilterMenu v-else-if="column.key === 'accountingSubject'" v-model="accountingSubjectFilter" size="compact" class="font-normal" :options="accountingSubjectFilterOptions" menu-width="240" aria-label="筛选财务核算科目" clear-button-label="清除财务核算科目筛选" />
                            <PlatformTableFilterMenu v-else v-model="expenseCategoryFilter" size="compact" class="font-normal" :options="expenseCategoryOptions" placeholder="全部" aria-label="筛选费用分类" clear-button-label="清除费用分类筛选" />
                          </div>
                          <ExpenseTableDateSort v-else-if="column.key === 'date'" v-model="expenseDateSort" :required="column.required" />
                          <div v-else-if="approvalMode && column.money" class="expense-detail-money-heading">
                            <span><span v-if="column.required" class="text-rose-500" aria-hidden="true">* </span>{{ column.label }}</span>
                            <output class="font-semibold tabular-nums text-slate-900" :aria-label="`${column.label}合计`"
                              :title="`${hasExpenseFilter ? '筛选合计' : '合计'}（${visibleExpenseEntries.length} 笔）`">{{ formatCurrency(filteredExpenseTotals[column.key]) }}</output>
                          </div>
                          <template v-else><span v-if="column.required" class="text-rose-500" aria-hidden="true">* </span>{{ column.label }}<span v-if="column.key === 'receipts' && column.required" class="sr-only">（必填）</span></template>
                        </th>
                      </template>
                      <template v-else><th scope="col">费用内容</th><th scope="col">费用发生日期</th><th class="text-right">报销金额</th><th>发票信息</th><th class="text-right">可抵扣税额</th><th>校验状态</th><th>对应附件</th></template>
                      <th v-if="detailDesktop" scope="col" class="expense-detail-item-review"><div class="flex flex-col items-start gap-1.5"><span>已阅</span><button v-if="isPendingApproval" type="button" class="inline-flex items-center gap-1 whitespace-nowrap rounded-md border border-blue-200 bg-white px-2 py-1 text-xs font-medium text-blue-700 hover:bg-blue-50 disabled:cursor-not-allowed disabled:opacity-50" aria-label="全部已阅" :disabled="itemControlsBusy || basicDirty || editDirty || !bulkReviewCandidates.length" title="批量标记本单各页费用已阅，跳过已标记问题的费用" @click.stop="setAllItemsReviewed"><CheckCheck class="h-3.5 w-3.5" aria-hidden="true" />{{ bulkReviewProgress ? '保存中…' : '全部已阅' }}</button></div></th>
                      <th scope="col" class="expense-detail-item-actions">{{ approvalMode ? EXPENSE_DETAILS_COLUMN.label : "操作" }}</th>
                    </tr></thead>
                    <tbody>
                      <tr v-for="({ item, index, matterGroup, allocationGroups }) in detailRows" :key="item.id"
                        :data-matter-color="detailDesktop && approvalMode ? matterGroup?.color : undefined"
                        :class="{ 'expense-matter-row': detailDesktop && approvalMode && matterGroup?.color, 'expense-detail-problem-row': markedNote(index) }"
                        :aria-label="detailDesktop ? `第${index + 1}条费用：${item.category || '未分类'}，${item.description || '未填写说明'}` : undefined">
                        <td v-if="detailDesktop && bulkActive && canEditExpenseItems" @click.stop @keydown.stop><input type="checkbox" class="accent-blue-600" :aria-label="`选择第${index + 1}条费用`" :checked="bulk.isSelected(item)" :disabled="bulkDisabled" @change="bulk.toggle(item, $event.target.checked)" /></td>
                        <template v-if="detailDesktop && approvalMode">
                          <template v-for="column in approvalFinanceColumns" :key="column.key">
                            <ExpenseDepartmentAllocationCell v-if="allocationGroups.length > 1 && column.key === 'accountingDepartment'"
                              :groups="allocationGroups" :department-width="approvalDepartmentWidth">
                              <template v-if="canEditItemField(item, column)" #departments>
                                <button type="button" class="expense-editable-value" :aria-label="`修改第${index + 1}条费用的费用归属`"
                                  aria-haspopup="dialog" :disabled="itemControlsBusy || basicDirty || editStale" @click="beginItemField(item, index, column)" />
                              </template>
                              <template v-if="canEditItemField(item, approvalBearerColumn)" #bearers>
                                <button type="button" class="expense-editable-value" :aria-label="`修改第${index + 1}条费用的费用承担人`"
                                  aria-haspopup="dialog" :disabled="itemControlsBusy || basicDirty || editStale" @click="beginItemField(item, index, approvalBearerColumn)" />
                              </template>
                            </ExpenseDepartmentAllocationCell>
                            <td v-else-if="allocationGroups.length <= 1 || column.key !== 'accountingBearers'" :class="{ 'text-right': column.money }">
                              <component :is="canEditItemField(item, column) ? 'button' : 'div'"
                                v-if="!['receipts', 'attachments'].includes(column.key)" :type="canEditItemField(item, column) ? 'button' : undefined"
                                :class="canEditItemField(item, column) ? 'expense-editable-value' : 'whitespace-pre-wrap wrap-anywhere'"
                                :aria-label="canEditItemField(item, column) ? `修改第${index + 1}条费用的${column.label}` : undefined"
                                :aria-haspopup="canEditItemField(item, column) ? 'dialog' : undefined" :disabled="canEditItemField(item, column) ? itemControlsBusy || basicDirty || editStale : undefined"
                                @click="beginItemField(item, index, column)">
                                <template v-if="column.key === 'description'">{{ item.description || '未填写' }}</template>
                                <template v-else-if="column.key === 'date'">{{ item.date || '未填写' }}</template>
                                <ExpenseMatterGroupLabel v-else-if="column.key === 'matterGroup'" :group="matterGroup" />
                                <ExpenseCategoryLabel v-else-if="column.key === 'category'" compact wrap-label :category="item.category || '未选择类型'" />
                                <template v-else-if="column.key === 'accountingSubject'">{{ accountingSubjectLabel(item) }}</template>
                                <template v-else-if="column.money">
                                  {{ approvalMoneyLabel(item, column.key) }}
                                  <span v-if="column.key === 'originalInvoiceAmount' && expenseInvoiceSurplusLabel(item)"
                                    class="mt-0.5 block truncate text-xs leading-tight" :title="expenseInvoiceSurplusLabel(item)">{{ expenseInvoiceSurplusLabel(item) }}</span>
                                </template>
                                <template v-else-if="column.key === 'project'">{{ engineeringProjectLabel(item) }}</template>
                                <template v-else-if="column.key === 'accountingDepartment'">{{ expenseOwnershipLabel(item, approverPeople) || "未填写" }}</template>
                                <ExpenseBearersSummary v-else-if="column.key === 'accountingBearers'" :item="item" :employees="approverPeople" />
                              </component>
                              <ExpenseItemFileLink v-else :item="item" :index="index" :kind="column.key" @preview="previewFiles = $event" />
                            </td>
                          </template>
                        </template>
                        <template v-else>
                        <td v-if="detailDesktop"><ExpenseMatterGroupLabel :group="matterGroup" /></td>
                        <td v-if="detailDesktop">
                          <ExpenseInlineDescription :model-value="item.description || ''" :label="'第' + (index + 1) + '条费用的费用说明'" readonly />
                        </td>
                        <td v-if="detailDesktop">
                          <ExpenseAttributionFields v-if="canEditExpenseItems" v-model="expenseDraftItems[index]" :field-id="`approval-expense-${item.id}`" compact
                            :disabled="itemControlsBusy || editStale" :show-required-errors="editRequired" :project-search-key="projectSearchKey"
                            :menu-z-index="200" :applicant-department="claim.department || ''" :department-manager="applicantDepartmentManager" />
                          <span v-else class="expense-attribution-summary whitespace-pre-line wrap-anywhere">{{ expenseAttributionSummary(item) }}</span>
                        </td>
                        <td>
                          <ExpenseCategoryPicker v-if="canEditExpenseItems" class="expense-inline-category" :model-value="item.category" @update:model-value="selectExpenseCategory(item, $event, subjectDefaults, detailDesktop)" :options="editCategories" variant="table" :aria-label="`第${index + 1}条费用的费用类型`"
                            :disabled="itemControlsBusy || editStale || editLoading || Boolean(editConfigError)" :invalid="editRequired && !item.category" />
                          <strong v-else><ExpenseCategoryLabel v-if="detailDesktop" compact :category="item.category || '未选择类型'" /><template v-else>{{ item.category }}</template></strong>
                          <small v-if="!detailDesktop">{{ item.description || claim.reason }}</small>
                          <small v-if="markedNote(index)" class="expense-detail-problem-note" :title="markedNote(index)">问题：{{ markedNote(index) }}</small>
                        </td>
                        <td>
                          <input v-if="canEditExpenseItems" v-model="item.date" type="date" class="expense-inline-input"
                            :aria-label="`第${index + 1}条费用的费用发生日期`" :disabled="itemControlsBusy || editStale" required :aria-invalid="editRequired && !item.date || undefined" />
                          <template v-else>{{ item.date || '未填写' }}</template>
                        </td>
                        <td class="text-right font-semibold">
                          <input v-if="canEditExpenseItems" v-model.number="item.amount" type="number" min="0" step="0.01" class="expense-inline-input text-right"
                            :aria-label="`第${index + 1}条费用的报销金额`" :disabled="itemControlsBusy || editStale" :title="formatCurrency(item.amount)"
                            :aria-invalid="editRequired && !(Number(item.amount) > 0) || undefined" @input="nextTick(() => recalculateDraft(item))" />
                          <template v-else>{{ formatCurrency(item.amount) }}</template>
                        </td>
                        <ExpenseInvoiceTableCells v-if="detailDesktop" :item="canEditExpenseItems ? draftTaxItem(item) : item" :index="index" @preview="showAttachments(item)" />
                        <td v-if="!detailDesktop"><strong>{{ item.invoiceType || (item.requiresInvoice === false ? '无需发票' : '票种待补充') }}</strong><small :title="item.invoiceNo">{{ item.invoiceNo || (item.requiresInvoice === false ? '无需发票' : '号码待补充') }}</small><small v-if="item.requiresInvoice !== false">开票日期：{{ item.invoiceDate || '未填写' }}</small></td>
                        <td v-if="!detailDesktop" class="text-right">{{ formatCurrency(item.deductibleTax) }}</td>
                        <td v-if="!detailDesktop"><span class="rounded-md px-2 py-1 text-xs font-semibold" :class="deductionClass(item)" :title="item.deductionReason">{{ item.deductionStatus || '待补充' }}</span></td>
                        <td v-if="!detailDesktop"><button type="button" class="text-xs font-semibold text-blue-600" :class="{ 'whitespace-nowrap': detailDesktop }" :aria-label="`查看 ${(item.receiptFiles?.length || 0) + (item.supplementFiles?.length || 0) + (item.routeFiles?.length || 0)} 个附件`" @click.stop="showAttachments(item)"><template v-if="!detailDesktop">查看 </template>{{ (item.receiptFiles?.length || 0) + (item.supplementFiles?.length || 0) + (item.routeFiles?.length || 0) }} 个附件</button></td>
                        </template>
                        <td v-if="detailDesktop" class="expense-detail-item-review">
                          <button v-if="isPendingApproval" type="button" class="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-semibold disabled:cursor-not-allowed disabled:opacity-60" :class="itemReview(item).reviewed ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : 'border-slate-200 bg-white text-slate-500 hover:border-emerald-300 hover:text-emerald-700'" :aria-label="`${itemReview(item).reviewed ? '取消' : '标记'}第${index + 1}条费用已阅`" :aria-pressed="itemReview(item).reviewed" :disabled="deciding || addingApprover || Boolean(reviewBusy) || editSaving || basicDirty || editDirty || Boolean(markedNote(index))" :title="markedNote(index) ? '请先取消问题标记再确认已阅' : itemReview(item).reviewed ? '已核对无问题，点击可取消已阅' : '点击标记已阅，表示已核对无问题'" @click.stop="setItemReview(item, !itemReview(item).reviewed)"><Check v-if="itemReview(item).reviewed" class="h-3.5 w-3.5" aria-hidden="true" />{{ reviewBusy === String(item.id) ? '保存中…' : itemReview(item).reviewed ? '已阅' : '未阅' }}</button>
                          <span v-else class="inline-flex items-center gap-1 text-xs font-semibold" :class="itemReview(item).reviewed ? 'text-emerald-700' : 'text-slate-400'"><Check v-if="itemReview(item).reviewed" class="h-3.5 w-3.5" aria-hidden="true" />{{ itemReview(item).reviewed ? '已阅' : '未阅' }}</span>
                          <small v-if="itemReview(item).reviewed" class="whitespace-normal break-words" :title="`${itemReview(item).nodeName || ''} · ${formatDateTime(itemReview(item).reviewedAt)}`">{{ itemReview(item).reviewer }}<br />{{ formatDateTime(itemReview(item).reviewedAt) }}</small>
                          <small v-if="reviewErrors[item.id]" class="whitespace-normal break-words !text-rose-600" role="alert">{{ reviewErrors[item.id] }}</small>
                        </td>
                        <td class="expense-detail-item-actions">
                          <div :class="{ 'expense-detail-action-list': detailDesktop }">
                            <button v-if="detailDesktop" type="button" class="expense-detail-view-button" :disabled="itemControlsBusy" :aria-label="`查看第${index + 1}条费用详情`" aria-haspopup="dialog" @click.stop="showItemDetail(index, $event)" @keydown.stop>详情</button>
                            <button v-if="isPendingApproval" type="button" class="inline-flex items-center gap-1 whitespace-nowrap text-xs font-semibold text-amber-700 hover:text-amber-900 disabled:opacity-50" :disabled="itemControlsBusy || basicDirty || editDirty" :aria-label="`${markedNote(index) ? '修改' : '标记'}第${index + 1}条费用的问题`" @click.stop="openReturnModal(null, index)"><MessageSquareWarning class="h-3.5 w-3.5" />{{ markedNote(index) ? '修改问题' : '标记问题' }}</button>
                            <span v-else-if="!detailDesktop && !approvalMode" class="text-xs text-slate-400">-</span>
                          </div>
                        </td>
                      </tr>
                      <tr v-if="(detailDesktop) && !pagedExpenseItems.length"><td :colspan="detailColumns.length" class="text-center text-slate-400" role="status">{{ hasExpenseFilter ? '没有符合筛选条件的费用' : '暂无费用明细' }}</td></tr>
                    </tbody>
                  </table>
                </div>
                <div v-if="!approvalMode" ref="detailTableScrollbar" class="expense-detail-horizontal-scroll" role="region" aria-label="横向滚动费用明细" tabindex="0" @scroll="syncDetailTableScroll"><div class="h-px" :style="{ width: `${detailTableWidth}px` }" /></div>
                <ExpensePagination v-if="!financeReviewGrouped" :page="detailPage" :pages="detailPages" :total="visibleExpenseEntries.length" aria-label="单据费用明细分页" @change="changeDetailPage" />
                <div v-if="detailDesktop && isPendingApproval" ref="checklistFooter" role="group" aria-label="审批人信息核对">
                  <ExpenseApprovalChecklist :items="checklist" :checked-count="checkedCount" embedded @check="setChecklistChecked" @toggle-all="toggleAll" />
                </div>
              </component>

              <details v-if="!detailDesktop && isPendingApproval" :key="`checklist-${claim.id}-${claim.status}`" ref="checklistSection" class="expense-detail-section expense-detail-collapsible" open>
                <summary class="expense-detail-section-header expense-detail-collapse-summary"><div><h3>审批人信息核对</h3><p>已核对 {{ checkedCount }} / {{ checklist.length }}</p></div><ChevronDown class="expense-detail-collapse-icon h-4 w-4" aria-hidden="true" /></summary>
                <ExpenseApprovalChecklist :items="checklist" :checked-count="checkedCount" @check="setChecklistChecked" @toggle-all="toggleAll" />
              </details>
              </div>
            </main>

            <aside v-if="showApprovalFlow" class="expense-detail-approval-column">
              <section class="expense-detail-section expense-detail-approval-flow">
                <header class="expense-detail-approval-flow-header"><div><h3>审批流程与意见</h3><p>{{ canSwitchApprovalView ? '点击审核节点切换界面' : '流程节点与审批记录' }}</p></div><span>{{ displayedComments.length }} 条{{ detailDesktop ? '记录' : '意见' }}</span></header>
                <div class="expense-detail-approval-scroll" :role="detailDesktop ? 'region' : undefined" :aria-label="detailDesktop ? '审批记录与操作' : undefined" :tabindex="detailDesktop ? 0 : undefined">
                <div class="expense-detail-approval-flow-list">
                  <article v-for="item in workflowTimeline" :key="item.id || item.label" class="expense-detail-approval-node" :class="`is-${item.state}`" :data-node-id="item.id" :aria-current="detailDesktop && ['current', 'returned'].includes(item.state) ? 'step' : undefined">
                    <div class="expense-detail-approval-node-head">
                      <span class="expense-detail-approval-node-icon"><Check v-if="item.state === 'done'" class="h-3.5 w-3.5" /><RotateCcw v-else-if="item.state === 'returned'" class="h-3.5 w-3.5" /><Clock3 v-else class="h-3.5 w-3.5" /></span>
                      <div class="min-w-0 flex-1">
                        <button v-if="canSwitchApprovalView && switchableApprovalNodes.some(node => node.id === item.id)" type="button"
                          class="expense-detail-node-view-button" :class="{ 'is-selected': displayedApprovalNodeId === item.id }"
                          :aria-label="`查看${item.label}审核界面`" :aria-pressed="displayedApprovalNodeId === item.id" :disabled="approvalViewSwitchDisabled"
                          @click="requestApprovalNodeView(item.id)"><strong>{{ item.label }}</strong><span>{{ displayedApprovalNodeId === item.id ? '查看中' : '查看界面' }}</span></button>
                        <strong v-else>{{ item.label }}</strong><small>{{ timelineNodeMeta(item) }}</small>
                      </div>
                      <em>{{ timelineNodeStatus(item) }}</em>
                      <button v-if="detailDesktop && canWithdraw && withdrawTargets.some(target => target.nodeId === item.id)" type="button" class="text-xs font-semibold text-amber-700 disabled:opacity-50" :disabled="itemControlsBusy || editDirty || basicDirty" @click="openWithdrawal(withdrawTargets.find(target => target.nodeId === item.id).key)">撤回到此节点</button>
                    </div>

                    <div v-if="commentsForNode(item.label).length" class="expense-detail-node-comments">
                      <article v-for="comment in commentsForNode(item.label)" :key="comment.displayKey || `${comment.author}-${comment.time}`" :aria-label="comment.changeEntries ? `${comment.author}的修改记录` : undefined">
                        <div><strong>{{ comment.author }}</strong><em>{{ comment.type }}</em></div>
                        <p v-if="comment.returnTarget?.name" class="text-amber-700">{{ comment.action === 'withdraw' || comment.type === '撤回' ? '撤回至' : '退回至' }}：{{ comment.returnTarget.type === 'start' ? '申请人' : comment.returnTarget.name }}</p>
                        <p v-if="comment.text" class="whitespace-pre-wrap break-words">{{ comment.text }}</p>
                        <ExpenseItemChangeLog v-if="detailDesktop" :changes="comment.changes" :entries="comment.changeEntries" :author="comment.author" />
                        <ul v-if="comment.returnItems?.length" class="space-y-2 pt-1"><li v-for="issue in comment.returnItems" :key="issue.id"><strong>{{ issue.label }}</strong><p class="whitespace-pre-wrap break-words">{{ issue.note || comment.text }}</p></li></ul>
                      </article>
                    </div>

                    <div v-if="isPendingApproval && item.label === claim.currentNode" class="expense-detail-current-action">
                      <div class="flex items-start justify-between gap-3"><div><h4>当前节点审批</h4><p>审批意见和操作将记录在“{{ claim.currentNode }}”</p></div><span>{{ item.owner }}</span></div>
                      <div class="expense-detail-check-notice" :class="{ 'is-complete': allChecked }"><span>{{ allChecked ? "审批核对已完成，可以通过" : `审批核对 ${checkedCount} / ${checklist.length}，完成全部核对后方可通过` }}</span><button v-if="!allChecked" type="button" @click="revealChecklist">去完成核对</button></div>
                      <div class="mt-3 flex flex-wrap gap-2"><button v-for="text in approvalChecklist.opinions" :key="text" type="button" class="expense-button-secondary h-8 min-h-8 px-3 text-xs" @click="applyQuickOpinion(text)">{{ text }}</button></div>
                      <p id="expense-opinion-hint" class="mt-3 text-xs text-slate-500">退回时须填写审批意见，费用问题可按需标记。</p>
                      <textarea ref="opinionInput" v-model.trim="opinion" rows="3" maxlength="1000" class="expense-input mt-3 min-h-[84px] resize-none py-2" :disabled="itemControlsBusy" aria-label="审批意见" :aria-invalid="returnOpinionMissing || undefined" :aria-describedby="returnOpinionMissing ? 'expense-opinion-error' : 'expense-opinion-hint'" placeholder="填写审批意见（退回时必填）" />
                      <p v-if="returnOpinionMissing" id="expense-opinion-error" class="mt-2 text-xs font-medium text-rose-600" role="alert">退回时必须填写审批意见。</p>
                      <p v-if="claim.status === 'payment' && !needsPaymentDetails" role="status" class="text-xs text-slate-600">付款确认需两位指定人员全部会签，最后一位确认人填写付款信息并上传凭证。</p>
                      <ExpensePaymentForm v-if="needsPaymentDetails" v-model="payment" :disabled="itemControlsBusy" @proof="paymentProof = $event" />
                      <p v-if="markedReturnItems.length" class="mt-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-800" role="status">已标记 {{ markedReturnItems.length }} 条费用，退回时将随审批意见一并提交。</p>
                      <p v-if="actionError && !returnModalOpen" class="mt-2 text-xs font-medium text-rose-600" role="alert">{{ actionError }}</p>
                      <p v-if="claim.returnTarget" class="mt-3 text-xs text-slate-500">退回至：{{ returnDestination }}</p>
                      <div class="mt-3 grid grid-cols-2 gap-2"><button type="button" class="expense-button-secondary text-amber-700" :disabled="itemControlsBusy" :title="`填写审批意见后退回${returnDestination}`" @click="returnClaim"><Undo2 class="h-4 w-4" />{{ deciding ? '处理中...' : '退回' }}</button><button type="button" class="expense-button-primary" :disabled="itemControlsBusy || !allChecked || markedReturnItems.length > 0" @click="approve"><Check class="h-4 w-4" />通过</button></div>
                      <button v-if="claim.status !== 'payment'" type="button" class="expense-button-dashed mt-2 w-full" :disabled="addingApprover || deciding" @click="reassigning = false; addApproverOpen = !addApproverOpen"><UserPlus class="h-4 w-4" />新增审批人</button>
                      <button v-if="claim.canManageWorkflow" type="button" class="expense-button-secondary mt-2 w-full" :disabled="addingApprover || deciding" @click="reassigning = true; addApproverOpen = true">改派当前处理人</button>
                      <div v-if="addApproverOpen" class="mt-2"><div class="flex gap-2"><ExpenseEmployeePicker v-model="addedApprover" :employees="approverPeople" label="审批人" :description="reassigning ? '按姓名、人员 ID、拼音或部门搜索，选择要改派的处理人。' : '按姓名、人员 ID、拼音或部门搜索，选择要加签的审批人。'" :loading="directoryLoading" :error="directoryError" :disabled="addingApprover || deciding" @open-change="personPickerOpen = $event" @retry="emit('retry-directory')" /><button type="button" class="expense-button-primary shrink-0" :disabled="!addedApprover || addingApprover || deciding" @click="addApprover">{{ addingApprover ? "添加中..." : "添加" }}</button></div><p v-if="addApproverError" class="mt-2 text-xs font-medium text-rose-600" role="alert">{{ addApproverError }}</p></div>
                    </div>
                  </article>
                </div>
                <details v-if="previousComments.length" class="border-t border-slate-200 p-3"><summary class="cursor-pointer text-xs font-semibold text-slate-600">查看之前的审批记录</summary><article v-for="comment in previousComments" :key="comment.displayKey || comment.time" class="mt-3 text-xs text-slate-600"><strong>第 {{ comment.submissionRound || 1 }} 轮 · {{ comment.role }} · {{ comment.author }}</strong><p>{{ formatDateTime(comment.time) }} · {{ comment.text }}</p><ExpenseItemChangeLog v-if="detailDesktop" :changes="comment.changes" :entries="comment.changeEntries" :author="comment.author" /></article></details>
                </div>
              </section>
            </aside>
          </div>
        </div>
        </aside>
      </div>
    </Transition>
  </Teleport>

  <Teleport to="body">
    <Transition name="expense-return-modal">
      <div v-if="returnModalOpen && claim && isPendingApproval" class="expense-return-modal-mask" v-backdrop-dismiss="closeReturnModal">
        <section ref="returnModalElement" class="expense-return-modal" role="dialog" aria-modal="true" aria-labelledby="expense-return-title" :aria-busy="deciding || Boolean(reviewBusy) || undefined" @click.stop @keydown.esc.stop="closeReturnModal" @keydown.tab="trapReturnFocus">
          <header class="expense-return-modal-header"><div><p>保存后可继续标记其他费用，退回时一并提交</p><h2 id="expense-return-title">{{ returnIssueNotes[selectedReturnIssue?.id] ? '修改费用问题' : '标记费用问题' }}</h2></div><button type="button" class="expense-icon-button" aria-label="关闭问题弹窗" :disabled="itemControlsBusy" @click="closeReturnModal"><X class="h-4 w-4" /></button></header>
          <div class="expense-return-modal-body">
              <div class="expense-return-modal-item"><strong>{{ selectedReturnIssue?.label }}</strong><span>{{ selectedReturnIssue?.description }}</span></div>
              <label class="expense-field"><span><i>*</i> 问题说明</span><textarea ref="returnReasonInput" v-model.trim="returnReason" rows="4" maxlength="500" :disabled="itemControlsBusy" aria-label="问题说明" :aria-describedby="actionError ? 'expense-return-error' : undefined" class="expense-input min-h-[110px] resize-none py-2" placeholder="例如：发票号码与金额不一致，请核对后重新填写" /><small class="text-right">{{ returnReason.length }} / 500</small></label>
              <p v-if="actionError" id="expense-return-error" class="mt-2 text-xs font-medium text-rose-600" role="alert">{{ actionError }}</p>
          </div>
          <footer class="expense-return-modal-footer"><button v-if="returnIssueNotes[selectedReturnIssue?.id]" type="button" class="mr-auto text-xs font-medium text-slate-500 hover:text-slate-800" @click="removeReturnIssue">取消标记</button><button type="button" class="expense-button-secondary" :disabled="itemControlsBusy" @click="closeReturnModal">取消</button><button type="button" class="expense-button-primary" :disabled="itemControlsBusy" @click="saveReturnIssue"><Check class="h-4 w-4" />保存问题</button></footer>
        </section>
      </div>
    </Transition>
  </Teleport>

  <ExpenseBulkEditDialog v-if="bulkField" :field="bulkField" :count="bulkSelected.length" :groups="expenseMatterGroups" :allow-group-create="claim?.approvalItemMatterGroupCreateSupported === true" :categories="editCategories" :subjects="subjectOptions" :departments="accountingDepartments" :employees="approverPeople" approval
    :busy="editSaving" :locked="bulkApplied" :save-disabled="!canEditExpenseItems || editStale || (editConfigRequired && (editLoading || Boolean(editConfigError))) || !editSupported || financeSaveBlocked"
    :error="editError || (editConfigRequired && editConfigError) || financeSaveError || (editStale ? '单据已变化，请放弃未保存部分后重新打开核对。' : '')" :progress="editProgress"
    :directory-loading="directoryLoading" :directory-error="directoryError" @retry-directory="emit('retry-directory')"
    @dirty-change="bulkDialogDirty = $event" @cancel="closeBulkField" @apply="saveBulkField" />
  <ExpenseApprovalFieldDialog v-if="activeItemField && activeItemDraft" :title="activeItemField.label" :dirty="editDirty" :busy="editSaving"
    :initial-focus-selector="activeItemField.key === 'accountingBearers' ? '[data-bearer-amount]:not([disabled])' : undefined"
    :save-disabled="editSaveDisabled" :error="editError || (editConfigRequired && editConfigError)" :suspended="Boolean(matterGroupItemId) || ownershipBearerDialogOpen"
    :notice="!editSupported ? '配套后端发布后可保存。' : groupSaveBlocked ? '新事项分组需发布配套后端后保存。' : financeSaveError"
    @cancel="cancelItemField" @save="saveItemField">
    <div v-if="activeItemField.key !== 'accountingBearers'" class="expense-field"><span><i v-if="activeItemField.required" class="text-rose-500" aria-hidden="true">*</i> {{ activeItemField.label }}</span>
      <textarea v-if="activeItemField.key === 'description'" v-model="activeItemDraft.description" class="expense-input py-2" rows="3" maxlength="500" aria-label="费用说明" :disabled="itemControlsBusy || editStale" />
      <textarea v-else-if="activeItemField.key === 'remark'" v-model="activeItemDraft.remark" class="expense-input py-2" rows="3" maxlength="500" aria-label="备注" :disabled="itemControlsBusy || editStale" />
      <input v-else-if="activeItemField.key === 'date'" v-model="activeItemDraft.date" type="date" class="expense-input" aria-label="费用发生日期" :disabled="itemControlsBusy || editStale" />
      <input v-else-if="['amount', 'distance'].includes(activeItemField.key)" :value="activeItemDraft[activeItemField.key]"
        type="number" min="0" step="0.01" class="expense-input" :aria-label="activeItemField.label" :disabled="itemControlsBusy || editStale"
        @input="updateDraftNumber(activeItemDraft, activeItemField.key, $event.target)" />
      <input v-else-if="['origin', 'destination'].includes(activeItemField.key)" v-model="activeItemDraft[activeItemField.key]" type="text" class="expense-input" :aria-label="activeItemField.label" :disabled="itemControlsBusy || editStale" />
      <ExpenseMatterGroupSelect v-else-if="activeItemField.key === 'matterGroup'" v-model="activeItemDraft.matterGroupId" :groups="expenseMatterGroups" aria-label="事项分组" :disabled="itemControlsBusy || editStale" @create="openMatterGroup(activeItemDraft)" />
      <ExpenseCategoryPicker v-else-if="activeItemField.key === 'category'" :model-value="activeItemDraft.category" @update:model-value="selectExpenseCategory(activeItemDraft, $event, subjectDefaults, true)" :options="editCategories" aria-label="费用类型" :disabled="itemControlsBusy || editStale || editLoading" wrap-label />
      <ExpenseAccountingSubjectField v-else-if="activeItemField.key === 'accountingSubject'" :model-value="expenseAccountingSubject(activeItemDraft, subjectDefaults)" :category="activeItemDraft.category" :options="subjectOptions" :clearable="Boolean(activeItemDraft.accountingSubject)" label="财务核算科目" :disabled="itemControlsBusy || editStale" @select-category="selectExpenseCategory(activeItemDraft, $event, subjectDefaults, true)" @update:model-value="selectIndependentSubject($event)" />
      <ExpenseApplicationAmountInput v-else-if="activeItemField.key === 'originalInvoiceAmount'" v-model="activeItemDraft"
        :field="activeItemField.key" :label="activeItemField.label" :disabled="itemControlsBusy || editStale" />
      <input v-else-if="EXPENSE_APPROVAL_MONEY_FIELDS[activeItemField.key]" :value="approvalAmountFor(activeItemDraft, EXPENSE_APPROVAL_MONEY_FIELDS[activeItemField.key])" type="number" min="0" max="9999999999.99" step="0.01" class="expense-input" :aria-label="activeItemField.label" :disabled="itemControlsBusy || editStale" @input="changeApprovalAmount(activeItemDraft, activeItemField.key, $event)" />
      <ExpenseAccountingDepartmentField v-else-if="activeItemField.key === 'accountingDepartment'" v-model="activeItemDraft"
        select-departments select-people :departments="accountingDepartments" :employees="approverPeople" required :show-required-errors="editRequired" :disabled="itemControlsBusy || editStale" />
      <ExpenseAttributionFields v-else-if="activeItemField.key === 'project'" v-model="activeItemDraft" project-only :field-id="`field-project-${activeItemDraft.id}`" label="工程项目" :menu-z-index="205" :disabled="itemControlsBusy || editStale" />
    </div>
    <div v-if="activeItemField.key === 'accountingDepartment' && isDepartmentExpense(activeItemDraft)" class="expense-field mt-4">
      <span><i class="text-rose-500" aria-hidden="true">*</i> 费用承担人</span>
      <ExpenseItemBearersField v-model="activeItemDraft" boxed hide-amounts select-department-first :departments="accountingDepartments" :employees="approverPeople"
        required :show-required-errors="editRequired" :disabled="itemControlsBusy || editStale" :loading="directoryLoading" :error="directoryError"
        @retry="emit('retry-directory')" @open-change="ownershipBearerDialogOpen = $event" />
    </div>
    <div v-if="activeItemField.key === 'accountingBearers'" class="expense-field">
      <span><i class="text-rose-500" aria-hidden="true">*</i> 费用承担人</span>
      <ExpenseItemBearersEditor v-model="activeItemDraft" select-department-first :departments="accountingDepartments"
        :employees="approverPeople" required :show-required-errors="editRequired" :disabled="itemControlsBusy || editStale" :loading="directoryLoading"
        :error="directoryError" @retry="emit('retry-directory')" />
    </div>
    <template v-if="activeItemField.key === 'project' && activeItemDraft.expenseAttribution === 'project'">
      <div class="expense-field">
        <span><i class="text-rose-500" aria-hidden="true">*</i> 费用承担人</span>
        <ExpenseBearersSummary :item="activeItemDraft" :employees="approverPeople" />
        <small v-if="editRequired && activeItemDraft.projectId && !hasExpenseBearers(activeItemDraft)" class="text-rose-600" role="alert">所选工程项目未配置费用承担人</small>
      </div>
    </template>
    <button v-if="editConfigError" type="button" class="expense-button-secondary mt-2" :disabled="itemControlsBusy" @click="loadCategories">重试加载费用类型</button>
  </ExpenseApprovalFieldDialog>
  <ExpenseItemDrawer v-if="detailDesktop && viewedItem" v-model="viewedItemModel" readonly :index="viewedItemIndex"
    :approval-file-editing="canEditItemFiles" :approval-field-editing="canEditExpenseItems && !editStale && !itemFilesDirty"
    :approval-view="approvalMode" :show-expense-attribution="false" :matter-groups="claim.matterGroups || []"
    :categories="[viewedItem.category].filter(Boolean)" :company="claim.company" :applicant-department="claim.department || ''"
    :department-manager="applicantDepartmentManager" invoice-tax-rules :busy="itemControlsBusy" :before-close="beforeViewedItemClose"
    :removable="canEditExpenseItems" :approval-remove="canEditExpenseItems" :remove-disabled="itemControlsBusy || editDirty || editStale || basicFieldOpen"
    :suspended="Boolean(previewFiles || activeItemField || closeConfirm || deleteTarget)" :validate-receipt-upload="validateApprovalReceiptUpload"
    @edit-field="beginItemField(viewedItem, viewedItemIndex, $event)" @close="viewedItemIndex = null"
    @remove="requestDeleteItem"
    @preview="previewDetailFile" @recognize="recognizeApprovalReceipt">
    <template #finance-fields><ExpenseApprovalFinanceFields :model-value="viewedItem" readonly :editable="canEditExpenseItems && !editStale && !itemFilesDirty" @edit-field="beginItemField(viewedItem, viewedItemIndex, $event)" :departments="accountingDepartments" :employees="approverPeople" :directory-loading="directoryLoading" :directory-error="directoryError" @retry="emit('retry-directory')" :subject-options="subjectOptions" :subject-defaults="subjectDefaults" /></template>
    <template v-if="itemFilesDirty || editRecognizing || (!activeItemField && (editError || editMessage))" #footer>
      <footer class="shrink-0 border-t border-slate-200 bg-white px-4 py-3">
        <p v-if="editError || itemFilesDirty && (financeSaveError || editConfigRequired && editConfigError)" class="mb-2 text-xs text-rose-600" role="alert">{{ editError || financeSaveError || editConfigError }}</p>
        <p v-else-if="editMessage && !itemFilesDirty && !editRecognizing" class="text-xs text-slate-600" role="status">{{ editMessage }}</p>
        <div v-if="itemFilesDirty || editRecognizing" class="flex flex-wrap items-center justify-end gap-2">
          <span v-if="editRecognizing" class="mr-auto text-xs text-slate-600" role="status">正在核对票据…</span>
          <template v-if="itemFilesDirty">
            <button v-if="editConfigRequired && editConfigError" type="button" class="expense-button-secondary" :disabled="editBusy" @click="loadCategories">重试加载费用类型</button>
            <button type="button" class="expense-button-secondary" :disabled="editBusy" @click="requestDiscardExpenses()">不保存</button>
            <button type="button" class="expense-button-primary" :disabled="editSaveDisabled" @click="saveViewedItemFiles">{{ editSaving ? '保存中…' : '保存票证和附件' }}</button>
          </template>
        </div>
      </footer>
    </template>
  </ExpenseItemDrawer>
  <PlatformConfirmDialog v-if="detailDesktop || bulkDeleteOpen" :open="bulkDeleteOpen" title="删除所选费用？"
    :message="bulkDeleteBusy ? `正在删除 ${bulkDeleteDone} / ${bulkDeleteTotal} 条费用…` : `将删除勾选的 ${bulkDeleteTotal} 条费用及对应附件，并重新汇总金额。删除后不可恢复；若中断，已完成的删除会保留，可重试其余费用。`"
    :busy="bulkDeleteBusy" :error="bulkDeleteError" @cancel="bulkDeletion.cancel" @confirm="bulkDeletion.confirm" />
  <PlatformConfirmDialog :open="Boolean(deleteTarget)" title="删除本条费用？"
    :message="`将删除第 ${deleteTarget?.position || ''} 条费用及其附件，并重新汇总金额。删除后不可恢复。`"
    :busy="deleteSaving" :error="deleteError" @cancel="cancelDeleteItem" @confirm="confirmDeleteItem" />
  <ExpenseMatterGroupDialog v-if="matterGroupItemId" :groups="expenseMatterGroups" create-hint="创建后，确认保存当前费用的事项分组。"
    @close="matterGroupItemId = null" @confirm="confirmMatterGroup" />
  <ExpenseAttachmentPreview :open="Boolean(previewFiles)" :title="previewFiles?.title" :files="previewFiles?.files || []" :selected-file="previewFiles?.selectedFile" @close="previewFiles = null" />
  <ExpenseClaimPrint ref="claimPrint" :claim="claim" />
</template>

<style scoped src="./expenseApprovalTable.css"></style>
<style scoped>
.expense-inline-input { width: 100%; min-width: 0; min-height: 30px; border: 1px solid var(--color-slate-200); border-radius: 6px; background: rgb(255 255 255 / 80%); padding: 4px 6px; font-size: 12px; }
.expense-inline-input:focus { outline: 2px solid var(--color-blue-400); outline-offset: -1px; }
.expense-detail-mask { position: fixed; inset: 0; z-index: 180; background-color: rgb(15 23 42 / 30%); backdrop-filter: blur(1px); }
.expense-detail-drawer { position: absolute; inset-block: 0; right: 0; isolation: isolate; display: flex; max-width: 96vw; min-width: min(640px, 100vw); flex-direction: column; container-type: inline-size; background: #f1f5f9; box-shadow: -18px 0 48px rgb(15 23 42 / 18%); }
.expense-detail-enter-active,
.expense-detail-leave-active { transition: background-color 200ms ease-out, backdrop-filter 200ms ease-out; }
.expense-detail-enter-active .expense-detail-drawer,
.expense-detail-leave-active .expense-detail-drawer { transition: transform 260ms cubic-bezier(0.16, 1, 0.3, 1); will-change: transform; }
.expense-detail-enter-from,
.expense-detail-leave-to { background-color: rgb(15 23 42 / 0%); backdrop-filter: blur(0); }
.expense-detail-enter-from .expense-detail-drawer,
.expense-detail-leave-to .expense-detail-drawer { transform: translateX(100%); }
.expense-detail-drawer.is-resizing { transition: none !important; }
.expense-detail-resize-handle { position: absolute; z-index: 4; inset-block: 0; left: -5px; width: 10px; cursor: ew-resize; outline: none; }
.expense-detail-resize-handle span { position: absolute; inset-block: 0; left: 4px; width: 3px; background: rgb(37 99 235 / 12%); transition: background 160ms ease, width 160ms ease; }
.expense-detail-resize-handle:hover span,
.expense-detail-resize-handle:focus-visible span,
.expense-detail-drawer.is-resizing .expense-detail-resize-handle span { width: 4px; background: #2563eb; }
.expense-detail-header { position: relative; z-index: 2; display: flex; min-height: 72px; flex-shrink: 0; align-items: flex-start; justify-content: space-between; gap: 16px; border-bottom: 1px solid #e2e8f0; padding: 12px 14px; background: #fff; }
.expense-detail-heading { display: flex; min-width: 0; align-items: flex-start; gap: 10px; }
.expense-detail-mark { width: 4px; height: 34px; flex-shrink: 0; border-radius: 2px; background: #2563eb; }
@media (min-width: 768px) {
  .is-approval-header { min-height: 56px; align-items: center; padding-block: 10px; }
  .is-approval-header .expense-detail-heading { flex: 1 1 auto; align-items: center; }
  .is-approval-header .expense-detail-mark { height: 24px; }
  .is-approval-header .expense-detail-identity { display: flex; flex: 1 1 auto; align-items: center; gap: 12px; }
  .is-approval-header .expense-detail-title-row { display: contents; }
  .is-approval-header :is(.expense-detail-context, .expense-detail-number) {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .is-approval-header .expense-detail-context { max-width: 32%; }
  .is-approval-header .expense-detail-status { flex: none; white-space: nowrap; }
  .is-approval-header .expense-detail-number { flex: none; max-width: 36%; margin-top: 0; }
  @container (max-width: 860px) {
    .is-approval-header .expense-detail-header-action { width: 36px; padding-inline: 0; }
    .is-approval-header .expense-detail-header-action > span { display: none; }
  }
}
.expense-detail-body { min-height: 0; flex: 1; overflow-y: auto; padding: 12px 16px 18px; background: #f1f5f9; }
.expense-detail-section { min-width: 0; border: 1px solid #e2e8f0; border-radius: 6px; background: #fff; box-shadow: 0 1px 2px rgb(15 23 42 / 4%); }
.expense-detail-workflow { overflow: hidden; padding: 14px 16px; }
.expense-detail-workflow-track { display: flex; min-width: 720px; align-items: center; overflow-x: auto; }
.expense-detail-step { display: flex; width: 32px; height: 32px; flex-shrink: 0; align-items: center; justify-content: center; border: 1px solid #e2e8f0; border-radius: 50%; color: #94a3b8; background: #fff; }
.expense-detail-step.is-done { border-color: #a7f3d0; color: #059669; background: #ecfdf5; }
.expense-detail-step.is-current { border-color: #bfdbfe; color: #2563eb; background: #eff6ff; }
.expense-detail-step.is-sent { border-color: #99f6e4; color: #0f766e; background: #f0fdfa; }
.expense-detail-step.is-returned { border-color: #fde68a; color: #d97706; background: #fffbeb; }
.expense-detail-layout { display: grid; min-width: 0; grid-template-columns: minmax(0, 1fr); gap: 12px; margin-top: 12px; }
.expense-detail-main,
.expense-detail-main-scroll { min-width: 0; }
.expense-detail-summary { --summary-padding-block: 14px; --summary-padding-inline: 16px; display: grid; overflow: hidden; grid-template-columns: repeat(3, minmax(0, 1fr)); border: 1px solid #e2e8f0; border-radius: 6px; background: #fff; box-shadow: 0 1px 2px rgb(15 23 42 / 4%); }
.expense-detail-summary > div { min-width: 0; border-right: 1px solid #e2e8f0; padding: var(--summary-padding-block) var(--summary-padding-inline); }
.expense-detail-summary > div:last-child { border-right: 0; }
.expense-detail-summary span { display: block; color: #64748b; font-size: 11px; font-weight: 600; }
.expense-detail-summary strong { display: block; overflow: hidden; margin-top: 5px; color: #0f172a; font-size: 16px; font-weight: 750; text-overflow: ellipsis; white-space: nowrap; font-variant-numeric: tabular-nums; }
.expense-detail-summary > div:first-child strong { font-size: 24px; }
.expense-detail-section-header { display: flex; min-height: 58px; align-items: center; justify-content: space-between; gap: 12px; border-bottom: 1px solid #e2e8f0; padding: 11px 16px; }
.expense-detail-section-header h3 { color: #0f172a; font-size: 14px; font-weight: 750; }
.expense-detail-section-header p { margin-top: 3px; color: #94a3b8; font-size: 11px; }
.expense-detail-collapse-summary { cursor: pointer; list-style: none; user-select: none; transition: background-color 160ms ease; }
.expense-detail-collapse-summary::-webkit-details-marker { display: none; }
.expense-detail-collapse-summary::marker { content: ""; }
.expense-detail-collapse-summary:hover { background: #f8fafc; }
.expense-detail-collapse-summary:focus-visible { outline: 2px solid #60a5fa; outline-offset: -2px; }
.expense-detail-collapsible:not([open]) > .expense-detail-collapse-summary { border-bottom-color: transparent; }
.expense-detail-collapse-icon { flex-shrink: 0; color: #64748b; transition: transform 180ms ease; }
.expense-detail-collapsible[open] > .expense-detail-collapse-summary .expense-detail-collapse-icon { transform: rotate(180deg); }
.expense-detail-facts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); background: #fff; }
.expense-detail-facts > div { min-width: 0; padding: 11px 12px; border-right: 1px solid #e2e8f0; border-bottom: 1px solid #e2e8f0; }
.expense-detail-facts > :nth-child(3n), .expense-detail-facts > div.is-wide { border-right: 0; }
.expense-detail-facts > :last-child { border-bottom: 0; }
.expense-detail-facts > div.is-wide { grid-column: 1 / -1; }
.expense-detail-facts dt { color: #94a3b8; font-size: 11px; }
.expense-detail-facts dd { margin: 4px 0 0; overflow: hidden; color: #334155; font-size: 13px; font-weight: 650; text-overflow: ellipsis; white-space: nowrap; }
.expense-detail-table-viewport { width: 100%; min-width: 0; max-width: 100%; overflow-x: hidden; }
.expense-detail-table-viewport.has-finance-columns { max-height: min(56dvh, 560px); overflow: auto; background: #fff; scrollbar-width: thin; }
.has-finance-columns thead { position: sticky; top: var(--expense-heading-top, 0px); z-index: 3; background: #f8fafc; box-shadow: 0 1px 0 #e2e8f0; }
.expense-detail-table-viewport.has-finance-columns::-webkit-scrollbar { height: 6px; }
.has-finance-columns .expense-detail-items-table :is(th, td) { padding-inline: 5px; }
.has-finance-columns .expense-detail-items-table td { padding-block: 6px; }
.has-finance-columns .expense-detail-items-table .text-right { white-space: nowrap; font-variant-numeric: tabular-nums; }
.expense-review-amount { width: 100%; min-height: 30px; border: 1px solid #d8e2ee; border-radius: 6px; padding: 3px 4px; background: #fff; color: #334155; text-align: right; font: inherit; appearance: textfield; }
.expense-review-amount::-webkit-inner-spin-button, .expense-review-amount::-webkit-outer-spin-button { appearance: none; margin: 0; }
.expense-review-amount:focus-visible { outline: 2px solid #93c5fd; outline-offset: -1px; }
.has-finance-columns .expense-detail-item-review button { gap: 4px; padding-inline: 5px; font-size: 11px; }
.has-finance-columns .expense-detail-item-review button svg { width: 12px; height: 12px; }
.has-finance-columns :deep(.expense-select-table .expense-select-chevron) { width: 13px; height: 13px; }
.expense-detail-item-actions { position: sticky; right: 0; z-index: 1; background: #fff; box-shadow: -1px 0 0 #e2e8f0; }
th.expense-detail-item-actions { z-index: 2; background: #f8fafc; }
.expense-detail-problem-row > td { background: #fffbeb; }
.expense-detail-problem-note { overflow: hidden; color: #b45309; text-overflow: ellipsis; white-space: nowrap; }
.has-finance-columns .expense-detail-problem-note { overflow: visible; text-overflow: clip; white-space: pre-wrap; overflow-wrap: anywhere; }
.expense-detail-action-list { display: flex; flex-direction: column; align-items: flex-start; gap: 2px; }
.expense-detail-view-button { min-height: 30px; border-radius: 6px; padding: 0 5px; color: var(--color-blue-600); font-size: 12px; font-weight: 600; }
.expense-detail-view-button:hover { background: var(--color-blue-50); }
.expense-detail-view-button:disabled { opacity: .6; cursor: not-allowed; }
.expense-detail-horizontal-scroll { height: 10px; overflow-x: scroll; overflow-y: hidden; border-top: 1px solid #e2e8f0; background: #f8fafc; }
.expense-detail-approval-column { min-width: 0; align-self: start; }
.expense-detail-approval-flow { overflow: hidden; border-top: 3px solid #2563eb; }
.expense-detail-approval-flow-header { display: flex; min-height: 62px; align-items: center; justify-content: space-between; gap: 12px; border-bottom: 1px solid #dbe4ee; padding: 12px 14px; background: #f8fafc; }
.expense-detail-approval-flow-header h3 { color: #0f172a; font-size: 14px; font-weight: 750; }
.expense-detail-approval-flow-header p { margin-top: 3px; color: #94a3b8; font-size: 11px; }
.expense-detail-approval-flow-header > span { flex-shrink: 0; color: #64748b; font-size: 11px; }
.expense-detail-approval-flow-list { display: grid; gap: 8px; padding: 10px; }
.expense-detail-approval-node { overflow: hidden; border: 1px solid #dbe4ee; border-radius: 6px; background: #fff; }
.expense-detail-approval-node.is-current { border-color: #60a5fa; box-shadow: 0 0 0 1px rgb(37 99 235 / 10%); }
.expense-detail-approval-node.is-sent { border-color: #5eead4; }
.expense-detail-approval-node.is-returned { border-color: #fbbf24; }
.expense-detail-approval-node-head { display: flex; min-height: 56px; align-items: center; gap: 10px; padding: 10px 11px; }
.expense-detail-approval-node.is-current > .expense-detail-approval-node-head { background: #eff6ff; }
.expense-detail-approval-node.is-sent > .expense-detail-approval-node-head { background: #f0fdfa; }
.expense-detail-approval-node.is-returned > .expense-detail-approval-node-head { background: #fffbeb; }
.expense-detail-approval-node-icon { display: flex; width: 24px; height: 24px; flex-shrink: 0; align-items: center; justify-content: center; border-radius: 50%; color: #64748b; background: #e2e8f0; }
.expense-detail-approval-node.is-done .expense-detail-approval-node-icon { color: #047857; background: #d1fae5; }
.expense-detail-approval-node.is-current .expense-detail-approval-node-icon { color: #fff; background: #2563eb; }
.expense-detail-approval-node.is-sent .expense-detail-approval-node-icon { color: #0f766e; background: #ccfbf1; }
.expense-detail-approval-node.is-returned .expense-detail-approval-node-icon { color: #92400e; background: #fde68a; }
.expense-detail-approval-node-head strong { display: block; overflow: hidden; color: #334155; font-size: 13px; text-overflow: ellipsis; white-space: nowrap; }
.expense-detail-approval-node.is-current .expense-detail-approval-node-head strong { color: #1d4ed8; }
.expense-detail-approval-node.is-sent .expense-detail-approval-node-head strong { color: #0f766e; }
.expense-detail-approval-node-head small { display: block; overflow: hidden; margin-top: 3px; color: #94a3b8; font-size: 10px; text-overflow: ellipsis; white-space: nowrap; }
.expense-detail-approval-node-head > em { flex-shrink: 0; border-radius: 4px; padding: 3px 6px; color: #64748b; background: #f1f5f9; font-size: 10px; font-style: normal; }
.expense-detail-approval-node.is-current .expense-detail-approval-node-head > em { color: #1d4ed8; background: #dbeafe; }
.expense-detail-approval-node.is-sent .expense-detail-approval-node-head > em { color: #0f766e; background: #ccfbf1; }
.expense-detail-node-comments { border-top: 1px solid #e2e8f0; padding: 5px 10px; background: #f8fafc; }
.expense-detail-node-comments > article { padding: 7px 2px; border-bottom: 1px solid #e2e8f0; }
.expense-detail-node-comments > article:last-child { border-bottom: 0; }
.expense-detail-node-comments article > div { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.expense-detail-node-comments strong { color: #475569; font-size: 11px; }
.expense-detail-node-comments em { color: #059669; font-size: 10px; font-style: normal; }
.expense-detail-node-comments p { margin-top: 4px; color: #64748b; font-size: 11px; line-height: 1.55; }
.expense-detail-current-action { border-top: 1px solid #bfdbfe; padding: 12px; background: #fff; }
.expense-detail-current-action h4 { color: #0f172a; font-size: 13px; font-weight: 750; }
.expense-detail-current-action h4 + p { margin-top: 3px; color: #64748b; font-size: 10px; }
.expense-detail-current-action > div:first-child > span { flex-shrink: 0; border-radius: 4px; padding: 3px 6px; color: #1d4ed8; background: #eff6ff; font-size: 10px; }
.expense-detail-check-notice { display: flex; min-height: 42px; align-items: center; justify-content: space-between; gap: 8px; margin-top: 10px; border: 1px solid #fed7aa; border-radius: 5px; padding: 8px 9px; color: #b45309; background: #fff7ed; font-size: 10px; }
.expense-detail-check-notice.is-complete { border-color: #a7f3d0; color: #047857; background: #ecfdf5; }
.expense-detail-check-notice button { flex-shrink: 0; border: 1px solid #93c5fd; border-radius: 4px; padding: 4px 7px; color: #1d4ed8; background: #fff; font-weight: 650; }
.expense-detail-check-notice button:hover { background: #eff6ff; }
.expense-detail-check-notice button:focus-visible { outline: 2px solid #60a5fa; outline-offset: 1px; }
.expense-return-modal-mask { position: fixed; inset: 0; z-index: 230; display: flex; align-items: center; justify-content: center; padding: 18px; background: rgb(15 23 42 / 30%); }
.expense-return-modal { width: min(430px, 100%); overflow: hidden; border: 1px solid #dbe4ee; border-radius: 10px; background: #fff; box-shadow: 0 20px 50px rgb(15 23 42 / 22%); }
.expense-return-modal-enter-active, .expense-return-modal-leave-active { transition: opacity 160ms ease; }
.expense-return-modal-enter-active .expense-return-modal, .expense-return-modal-leave-active .expense-return-modal { transition: transform 180ms ease, opacity 180ms ease; }
.expense-return-modal-enter-from, .expense-return-modal-leave-to { opacity: 0; }
.expense-return-modal-enter-from .expense-return-modal, .expense-return-modal-leave-to .expense-return-modal { transform: translateY(8px) scale(.98); opacity: 0; }
.expense-return-modal-header { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; border-bottom: 1px solid #e2e8f0; padding: 14px 16px; }
.expense-return-modal-header p { color: #64748b; font-size: 11px; }
.expense-return-modal-header h2 { margin-top: 4px; color: #0f172a; font-size: 16px; font-weight: 750; }
.expense-return-modal-body { display: grid; gap: 14px; padding: 16px; }
.expense-return-modal-item { display: grid; gap: 4px; border-left: 3px solid #f59e0b; border-radius: 5px; padding: 9px 10px; background: #fffbeb; }
.expense-return-modal-item strong { color: #78350f; font-size: 13px; }
.expense-return-modal-item span { color: #92400e; font-size: 11px; }
.expense-return-modal-footer { display: flex; align-items: center; justify-content: flex-end; gap: 10px; border-top: 1px solid #e2e8f0; padding: 12px 16px; background: #f8fafc; }
@media (min-width: 768px) {
  .expense-detail-horizontal-scroll { height: var(--expense-scrollbar-lane); }
  .expense-detail-table-viewport { overflow-x: auto; scrollbar-width: none; }
  .expense-detail-table-viewport.has-finance-columns { max-height: none; overflow-y: hidden; }
  .expense-detail-table-viewport::-webkit-scrollbar { height: 0; }
  .expense-detail-table-viewport:focus-visible { outline: 2px solid var(--color-blue-300); outline-offset: -2px; }
  .expense-detail-items-table { width: 100%; }
  .expense-detail-action-list { display: flex; flex-direction: column; align-items: flex-start; gap: 2px; }
  .expense-detail-view-button { min-height: 30px; border-radius: 6px; padding: 0 5px; color: var(--color-blue-600); font-size: 12px; font-weight: 600; }
  .expense-detail-view-button:hover { background: var(--color-blue-50); }
  .expense-detail-view-button:disabled { opacity: .6; cursor: not-allowed; }
  .expense-detail-items-table :deep(.expense-attribution-summary.platform-picker-control) { border-color: transparent; background: transparent; }
  .expense-detail-items-table :deep(.expense-attribution-summary.platform-picker-control:hover), .expense-detail-items-table :deep(.expense-attribution-summary.platform-picker-control:focus-within) { border-color: var(--color-blue-400); }
  .expense-attribution-summary :deep(button.platform-picker-trigger) { padding: 0 16px 0 0; font-size: inherit; text-overflow: clip; }
  .expense-attribution-summary :deep(.platform-picker-chevron) { right: 1px; width: 12px; }
  .expense-detail-items-table { --detail-cell-padding: 6px; font-size: 13px; }
  .expense-detail-items-table th,
  .expense-detail-items-table :deep(td) { padding-inline: var(--detail-cell-padding); }
  .expense-detail-items-table :deep(td) { padding-block: 7px; }
  .expense-detail-items-table :deep(.expense-category-label) { gap: 4px; }
  .expense-detail-items-table :deep(.expense-category-label > span:last-child) { white-space: normal; overflow: visible; text-overflow: clip; }
  .expense-detail-items-table :deep(.expense-select-table.expense-select-wrap .expense-select-trigger) { min-height: 30px; padding-block: 5px; }
  .expense-detail-items-table :deep(.expense-inline-category .expense-select-trigger) { gap: 3px; padding-inline: 5px; }
  .expense-detail-items-table :deep(.expense-inline-category .expense-select-chevron) { width: 12px; }
  .expense-detail-items-table :deep(.expense-inline-category .expense-category-symbol) { width: 18px; height: 18px; }
  .expense-detail-items-table :deep(.expense-inline-category .expense-category-label > span:last-child) { min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .expense-detail-items-table :deep(.text-right) { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .expense-detail-items-table :deep(td strong),
  .expense-detail-items-table :deep(td small) { overflow-wrap: anywhere; }
  /* Fix both review controls together so the action column never covers “已阅”. */
  .expense-detail-item-review { position: sticky; right: var(--expense-detail-action-width); z-index: 1; box-shadow: -1px 0 0 var(--color-slate-200), -5px 0 8px rgb(15 23 42 / 4%); }
  .expense-detail-items-table td.expense-detail-item-review,
  .expense-detail-items-table td.expense-detail-item-actions { background: var(--color-white); }
  /* Group and problem rows already set their full-row color. Only plain rows
     need separate opaque zebra/hover backgrounds for the sticky columns. */
  .expense-detail-items-table tr:where(:not(.expense-matter-row):not(.expense-detail-problem-row)):nth-child(even) > .expense-detail-item-review,
  .expense-detail-items-table tr:where(:not(.expense-matter-row):not(.expense-detail-problem-row)):nth-child(even) > .expense-detail-item-actions { background: #fbfdff; }
  .expense-detail-items-table tr:where(:not(.expense-matter-row):not(.expense-detail-problem-row)):hover > .expense-detail-item-review,
  .expense-detail-items-table tr:where(:not(.expense-matter-row):not(.expense-detail-problem-row)):hover > .expense-detail-item-actions { background: inherit; }
  .expense-detail-items-table .expense-detail-problem-row > :deep(td) { background: var(--color-amber-50); }
  th.expense-detail-item-review { z-index: 2; background: var(--color-slate-50); }
  /* Keep the workflow and overview outside the two independent scroll areas. */
  .expense-detail-body { display: flex; flex-direction: column; overflow: hidden; }
  .expense-detail-workflow { flex: 0 0 auto; }
  .expense-detail-workflow-track { min-width: 0; gap: 12px; }
  .expense-detail-workflow-track > li { min-width: 144px; }
  .expense-detail-layout { flex: 1; min-height: 0; grid-template-rows: auto minmax(0, 1fr); }
  /* Approval stays beside the expenses, including when the drawer is narrowed. */
  .expense-detail-layout.is-approval { --approval-column-width: clamp(280px, 22cqw, 320px); grid-template-columns: minmax(0, 1fr) var(--approval-column-width); }
  .expense-detail-main { display: flex; min-height: 0; flex-direction: column; grid-column: 1; grid-row: 2; }
  .expense-detail-summary { grid-column: 1; grid-row: 1; grid-template-columns: minmax(0, 2fr) minmax(0, 1fr) minmax(0, 1.3fr); }
  .expense-detail-summary > .expense-detail-summary-amounts { display: flex; flex-wrap: wrap; gap: 1px; padding: 0; background: var(--color-white); }
  .expense-detail-summary-amounts > div { flex: 1 1 calc(110px + 2 * var(--summary-padding-inline)); min-width: 0; padding: var(--summary-padding-block) var(--summary-padding-inline); background: var(--color-white); }
  .expense-detail-summary.is-approval-summary { grid-template-columns: repeat(5, minmax(0, 1fr)); }
  .expense-detail-summary.is-approval-summary > .expense-detail-summary-amounts { display: contents; }
  .is-approval-summary .expense-detail-summary-amounts > div { border-right: 1px solid #e2e8f0; }
  .expense-detail-summary strong { overflow: visible; white-space: normal; overflow-wrap: anywhere; }
  .expense-detail-summary-amounts > div,
  .expense-detail-summary > div:not(.expense-detail-summary-amounts) { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px 10px; }
  .expense-detail-summary span { flex-shrink: 0; font-size: 12px; }
  .expense-detail-summary strong,
  .expense-detail-summary > div:first-child strong { margin-top: 0; font-size: 18px; white-space: nowrap; }
  .expense-detail-inline-heading > div { display: flex; min-width: 0; flex-wrap: wrap; align-items: baseline; gap: 6px 12px; }
  .expense-detail-inline-heading h3 { flex-shrink: 0; }
  .expense-detail-inline-heading p { margin-top: 0; font-size: 12px; }
  .expense-detail-main-scroll { flex: 1; min-height: 0; overflow-y: auto; overscroll-behavior: contain; scroll-padding-block: 12px; }
  .expense-detail-main-scroll:focus-visible,
  .expense-detail-approval-scroll:focus-visible { outline: 2px solid var(--color-blue-300); outline-offset: -2px; }
  .expense-detail-category-heading, .expense-detail-money-heading { display: grid; gap: 5px; padding-block: 7px; font-weight: 600; }
  .expense-detail-category-heading :deep(.platform-picker-trigger) { font-size: 12px; font-weight: 400; }

  /* A single timeline provides hierarchy; only the active approval has an action panel. */
  .expense-detail-approval-column { min-height: 0; align-self: stretch; position: static; grid-column: 2; grid-row: 1 / 3; }
  .expense-detail-approval-flow { display: flex; height: 100%; min-height: 0; flex-direction: column; border-top-width: 1px; border-top-color: var(--color-slate-200); }
  .expense-detail-approval-flow-header { flex: 0 0 auto; background: var(--color-white); padding: 14px 16px; }
  .expense-detail-approval-flow-header h3 { display: flex; align-items: center; gap: 8px; }
  .expense-detail-approval-flow-header h3::before { content: ""; width: 3px; height: 14px; border-radius: 2px; background: var(--color-blue-600); }
  .expense-detail-approval-flow-header p { margin-top: 5px; font-size: 12px; color: var(--color-slate-500); }
  .expense-detail-approval-flow-header > span { border-radius: 6px; padding: 4px 8px; background: var(--color-slate-100); font-size: 12px; }
  .expense-detail-approval-scroll { flex: 1; min-height: 0; overflow-y: auto; overscroll-behavior: contain; scroll-padding-block: 12px; }
  .expense-detail-approval-flow-list { gap: 0; padding: 16px; }
  .expense-detail-approval-node { position: relative; overflow: visible; padding-bottom: 18px; border: 0; border-radius: 0; background: transparent; box-shadow: none; }
  .expense-detail-approval-node:last-child { padding-bottom: 0; }
  .expense-detail-approval-node:not(:last-child)::before { content: ""; position: absolute; left: 12px; top: 30px; bottom: 4px; border-left: 1px solid var(--color-slate-200); }
  .expense-detail-approval-node-head { min-height: 46px; padding: 0; align-items: flex-start; background: transparent; }
  .expense-detail-approval-node-icon { width: 26px; height: 26px; margin-top: 2px; }
  .expense-detail-approval-node-head strong { font-weight: 650; line-height: 20px; white-space: normal; overflow-wrap: anywhere; }
  .expense-detail-approval-node-head small { font-size: 12px; line-height: 18px; color: var(--color-slate-500); white-space: normal; overflow-wrap: anywhere; }
  .expense-detail-node-view-button { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; width: 100%; border-radius: 6px; padding: 3px 6px; text-align: left; color: var(--color-slate-700); }
  .expense-detail-node-view-button > span { font-size: 12px; font-weight: 400; color: var(--color-blue-600); }
  .expense-detail-node-view-button:hover, .expense-detail-node-view-button.is-selected { background: var(--color-blue-50); color: var(--color-blue-700); }
  .expense-detail-node-view-button.is-selected { box-shadow: inset 0 0 0 1px var(--color-blue-200); }
  .expense-detail-node-view-button:focus-visible { outline: 2px solid var(--color-blue-300); outline-offset: 2px; }
  .expense-detail-node-view-button:disabled { cursor: not-allowed; opacity: .55; }
  .expense-detail-approval-node-head > em { margin-top: 2px; font-size: 11px; }
  .expense-detail-approval-node.is-current { box-shadow: none; }
  .expense-detail-approval-node.is-current > .expense-detail-approval-node-head,
  .expense-detail-approval-node.is-sent > .expense-detail-approval-node-head,
  .expense-detail-approval-node.is-returned > .expense-detail-approval-node-head { background: transparent; }
  .expense-detail-node-comments { margin: 8px 0 0 36px; border: 0; border-radius: 6px; padding: 4px 10px; background: var(--color-slate-50); }
  .expense-detail-node-comments strong,
  .expense-detail-node-comments em,
  .expense-detail-node-comments p { font-size: 12px; }
  .expense-detail-node-comments p { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.7; }
  .expense-detail-current-action { margin: 10px 0 0 36px; border: 1px solid var(--color-blue-100); border-radius: 8px; padding: 12px; }
  .expense-detail-current-action h4 + p,
  .expense-detail-current-action > div:first-child > span,
  .expense-detail-check-notice { font-size: 12px; line-height: 1.6; }
  .expense-detail-check-notice { flex-wrap: wrap; gap: 8px; }

  @container (width < 1200px) {
    .expense-detail-summary.is-approval-summary { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .is-approval-summary .expense-detail-summary-amounts > div { border-bottom: 1px solid #e2e8f0; }
    .is-approval-summary .expense-detail-summary-amounts > div:nth-child(even) { border-right: 0; }
    .expense-detail-summary.is-approval-summary > div:last-child { grid-column: 1 / -1; }
  }
  @container (width < 900px) {
    .expense-detail-summary.is-approval-summary { grid-template-columns: minmax(0, 1fr); }
    .is-approval-summary .expense-detail-summary-amounts > div { border-right: 0; border-bottom: 1px solid var(--color-slate-200); }
  }
  @container (width < 1100px) {
    .expense-detail-layout.is-approval .expense-detail-summary:not(.is-approval-summary) { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .expense-detail-layout.is-approval .expense-detail-summary:not(.is-approval-summary) .expense-detail-summary-amounts { grid-column: 1 / -1; border-right: 0; border-bottom: 1px solid var(--color-slate-200); }
  }
}
.has-finance-columns :is(.expense-detail-item-review, .expense-detail-item-actions) { position: static; box-shadow: none; }
@media (max-width: 767px) {
  .expense-detail-workflow-track { scrollbar-color: #cbd5e1 transparent; scrollbar-width: thin; }
  .expense-detail-horizontal-scroll { scrollbar-color: #94a3b8 #e2e8f0; scrollbar-width: thin; }
  .expense-detail-horizontal-scroll::-webkit-scrollbar { height: 8px; }
  .expense-detail-horizontal-scroll::-webkit-scrollbar-track { background: #e2e8f0; }
  .expense-detail-horizontal-scroll::-webkit-scrollbar-thumb { border: 2px solid #e2e8f0; border-radius: 4px; background: #94a3b8; }
  .expense-detail-horizontal-scroll::-webkit-scrollbar-thumb:hover { background: #64748b; }
  .expense-detail-drawer { width: 100% !important; min-width: 100%; max-width: none; }
  .expense-detail-resize-handle { display: none; }
  .expense-detail-header { min-height: 64px; flex-wrap: wrap; padding: 10px; }
  .expense-detail-body { padding: 10px; }
  .expense-detail-summary { grid-template-columns: 1fr; }
  .expense-detail-summary.is-approval-summary > .expense-detail-summary-amounts { display: contents; }
  .is-approval-summary .expense-detail-summary-amounts > div { padding: var(--summary-padding-block) var(--summary-padding-inline); border-bottom: 1px solid #e2e8f0; }
  .expense-detail-summary > div { border-right: 0; border-bottom: 1px solid #e2e8f0; }
  .expense-detail-summary > div:last-child { border-bottom: 0; }
  .expense-detail-facts { grid-template-columns: 1fr; }
  .expense-detail-facts > div { border-right: 0; }
}
@media (prefers-reduced-motion: reduce) {
  .expense-detail-enter-active,
  .expense-detail-leave-active,
  .expense-detail-enter-active .expense-detail-drawer,
  .expense-detail-leave-active .expense-detail-drawer { transition-duration: 1ms; }
}
</style>
