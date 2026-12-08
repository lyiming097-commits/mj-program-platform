import { computed, readonly, ref, shallowRef } from "vue";

import { apiGet, apiPost, apiUpload } from "@/api";
import { sumBy } from "@/utils/formatters";
import { createExpenseClaimFormData } from "@/utils/expenseClaimPayload";

const claims = ref([]);
const approvals = ref([]);
const pendingApprovalCount = shallowRef(0);
const returnedClaimCount = shallowRef(0);
const returnNoticeError = shallowRef("");
let returnNoticeRequest = 0;
const ccClaims = ref([]);
const ccAccess = ref({ canView: false, unreadCount: 0 });
const reportClaims = ref([]);
const reportAccess = ref({ allowedScopes: ["personal"], currentDepartment: "未设置部门", monthlyBenchmarks: [] });
const notification = shallowRef(null);
const loading = shallowRef(false);
const error = shallowRef("");
let notificationTimer = null;
let workspaceRequest = null;

const reportSummary = computed(() => {
  const submitted = claims.value.filter((claim) => claim.status !== "draft");
  const completed = submitted.filter((claim) => ["paid", "completed"].includes(claim.status));
  const pending = submitted.filter((claim) => ["approving", "finance", "payment"].includes(claim.status));
  return {
    total: sumBy(submitted, (claim) => claim.amount),
    completed: sumBy(completed, (claim) => claim.amount),
    pending: sumBy(pending, (claim) => claim.amount),
    count: submitted.length,
  };
});

function showNotification(message, type = "success") {
  if (notificationTimer) window.clearTimeout(notificationTimer);
  notification.value = { id: Date.now(), message, type };
  notificationTimer = window.setTimeout(() => {
    notification.value = null;
    notificationTimer = null;
  }, 3200);
}

async function loadWorkspace() {
  if (workspaceRequest) return workspaceRequest;
  workspaceRequest = loadWorkspaceData();
  try { return await workspaceRequest; } finally { workspaceRequest = null; }
}

async function loadWorkspaceData() {
  loading.value = true;
  error.value = "";
  try {
    const [claimData, approvalData, ccData, reportData] = await Promise.all([
      apiGet("/api/maijie-expense/claims"),
      apiGet("/api/maijie-expense/approvals"),
      apiGet("/api/maijie-expense/cc"),
      apiGet("/api/maijie-expense/reports/claims"),
      refreshReturnedClaimCount(),
    ]);
    claims.value = Array.isArray(claimData?.items) ? claimData.items : [];
    approvals.value = Array.isArray(approvalData?.items) ? approvalData.items : [];
    pendingApprovalCount.value = Number(approvalData?.pendingCount || 0);
    ccClaims.value = Array.isArray(ccData?.items) ? ccData.items : [];
    ccAccess.value = { canView: Boolean(ccData?.canView), unreadCount: Number(ccData?.unreadCount || 0) };
    reportClaims.value = Array.isArray(reportData?.items) ? reportData.items : [];
    reportAccess.value = {
      allowedScopes: Array.isArray(reportData?.allowedScopes) ? reportData.allowedScopes : ["personal"],
      currentDepartment: String(reportData?.currentDepartment || "未设置部门"),
      monthlyBenchmarks: Array.isArray(reportData?.monthlyBenchmarks) ? reportData.monthlyBenchmarks : [],
    };
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : "报销数据加载失败";
    throw reason;
  } finally {
    loading.value = false;
  }
}

async function refreshReturnedClaimCount() {
  const requestId = ++returnNoticeRequest;
  try {
    // The collection is scoped to the effective applicant. Use the server's
    // filtered total, not the first page or the document page's active filters.
    const data = await apiGet("/api/maijie-expense/claims?status=returned&page=1");
    if (requestId !== returnNoticeRequest) return;
    if (!Number.isInteger(data?.count) || data.count < 0) throw new Error("退回数量无效");
    returnedClaimCount.value = data.count;
    returnNoticeError.value = "";
  } catch {
    if (requestId === returnNoticeRequest) returnNoticeError.value = "退回提醒更新失败，请重试";
  }
}

async function markCcRead(recordId) {
  if (!recordId) return;
  const wasUnread = ccClaims.value.some((claim) => claim.ccRecordId === recordId && !claim.ccReadAt);
  await apiPost(`/api/maijie-expense/cc/${recordId}/read`, {});
  ccClaims.value = ccClaims.value.map((claim) => claim.ccRecordId === recordId ? { ...claim, ccReadAt: new Date().toISOString() } : claim);
  ccAccess.value = { ...ccAccess.value, unreadCount: Math.max(0, ccAccess.value.unreadCount - (wasUnread ? 1 : 0)) };
}

async function saveClaim(payload, { submit = false } = {}) {
  const formData = createExpenseClaimFormData(payload);
  const data = await apiUpload(`/api/maijie-expense/claims/save${submit ? "?submit=1" : ""}`, formData, { timeoutMs: 120000 });
  const item = data.item;
  claims.value = [item, ...claims.value.filter((claim) => claim.recordId !== item.recordId)];
  if (submit && item.canApprove) approvals.value = [item, ...approvals.value.filter((claim) => claim.recordId !== item.recordId)];
  if (submit) reportClaims.value = [item, ...reportClaims.value.filter((claim) => claim.recordId !== item.recordId)];
  void refreshReturnedClaimCount();
  showNotification(submit ? "报销单已提交审批" : "草稿已保存");
  return item;
}

async function decideApproval(claimId, decision, note = "", checklist = [], returnItems = [], context = {}) {
  const body = { decision, note, checklist, returnItems, submissionRound: context.submissionRound, nodeId: context.nodeId, revision: context.revision, operationKey: context.operationKey, payment: context.payment };
  const formData = new FormData();
  formData.append("payload", JSON.stringify(body));
  if (context.proof) formData.append("proof", context.proof, context.proof.name);
  const data = context.proof ? await apiUpload(`/api/maijie-expense/approvals/${claimId}/decision`, formData) : await apiPost(`/api/maijie-expense/approvals/${claimId}/decision`, body);
  const item = data.item;
  claims.value = claims.value.map((claim) => claim.recordId === item.recordId ? item : claim);
  approvals.value = approvals.value.map((claim) => claim.recordId === item.recordId ? item : claim);
  reportClaims.value = reportClaims.value.map((claim) => claim.recordId === item.recordId ? item : claim);
  void refreshReturnedClaimCount();
  showNotification(decision === "return" ? `报销单已退回${item.status === "returned" ? "申请人" : item.currentNode}` : ["completed", "paid"].includes(item.status) ? "报销流程已完成" : `处理成功，当前${item.currentNode}`, decision === "return" ? "warning" : "success");
  return item;
}

function acceptAmendedClaim(item) {
  for (const collection of [claims, approvals, ccClaims, reportClaims]) {
    collection.value = collection.value.map(claim => claim.recordId === item.recordId ? { ...claim, ...item } : claim);
  }
  showNotification("费用修改已保存，请重新核对该条费用");
}

async function loadClaimDetail(recordId) {
  const data = await apiGet(`/api/maijie-expense/claims/${recordId}`);
  return data.item;
}

async function addApprover(claimId, userId, context = {}) {
  const data = await apiPost(`/api/maijie-expense/approvals/${claimId}/approvers`, { userId, ...context });
  const item = data.item;
  approvals.value = approvals.value.map((claim) => claim.recordId === item.recordId ? item : claim);
  reportClaims.value = reportClaims.value.map((claim) => claim.recordId === item.recordId ? item : claim);
  showNotification(`${data.approver?.name || "审批人"}已加入当前流程`);
  return item;
}

async function withdrawClaim({ claimId, ...context }) {
  const data = await apiPost(`/api/maijie-expense/claims/${claimId}/withdraw`, context);
  const item = data.item;
  for (const collection of [claims, approvals, reportClaims]) {
    collection.value = collection.value.map(claim => claim.recordId === item.recordId ? item : claim);
  }
  if (item.status === "draft") {
    approvals.value = approvals.value.filter(claim => claim.recordId !== item.recordId);
    reportClaims.value = reportClaims.value.filter(claim => claim.recordId !== item.recordId);
  }
  // Refresh counters independently: a refresh failure cannot undo a committed withdrawal.
  void loadWorkspace().catch(() => showNotification("撤回已成功，列表更新失败，请刷新页面", "warning"));
  showNotification(`报销单已撤回至${item.status === "draft" ? "草稿" : item.currentNode}`);
  return item;
}

async function deleteClaim(claim) {
  await apiPost(`/api/maijie-expense/claims/${claim.recordId}/delete`, { revision: claim.revision });
  claims.value = claims.value.filter(item => item.recordId !== claim.recordId);
  approvals.value = approvals.value.filter(item => item.recordId !== claim.recordId);
  reportClaims.value = reportClaims.value.filter(item => item.recordId !== claim.recordId);
  showNotification("报销单已删除");
}

export function useExpenseWorkspace() {
  return {
    claims: readonly(claims),
    approvals: readonly(approvals),
    pendingApprovalCount: readonly(pendingApprovalCount),
    returnedClaimCount: readonly(returnedClaimCount),
    returnNoticeError: readonly(returnNoticeError),
    refreshReturnedClaimCount,
    ccClaims: readonly(ccClaims),
    ccAccess: readonly(ccAccess),
    reportClaims: readonly(reportClaims),
    reportAccess: readonly(reportAccess),
    notification: readonly(notification),
    loading: readonly(loading),
    error: readonly(error),
    reportSummary,
    loadWorkspace,
    loadClaimDetail,
    saveClaim,
    acceptAmendedClaim,
    addApprover,
    decideApproval,
    markCcRead,
    withdrawClaim,
    deleteClaim,
    showNotification,
  };
}
