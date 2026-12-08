export const EXPENSE_WORKFLOW_STATUS_OPTIONS = [
  { value: "all", label: "全部状态" },
  { value: "draft", label: "待提交" },
  { value: "approving", label: "审批中" },
  { value: "finance", label: "财务审核中" },
  { value: "payment", label: "付款确认中" },
  { value: "returned", label: "已退回" },
  { value: "completed", label: "已完成" },
  { value: "paid", label: "已付款" },
];

const workflowLabels = new Map(EXPENSE_WORKFLOW_STATUS_OPTIONS.map(({ value, label }) => [value, label]));

export function workflowStatusLabel(status) {
  return workflowLabels.get(status) || "未知状态";
}

// Documents use the existing grouped filters, while reports show exact stages.
export function documentStatusLabel(claim, selectedStatus = "all") {
  // Submitted is an inclusive history filter, including completed and paid claims.
  if (selectedStatus === "submitted" && !["draft", "returned"].includes(claim.status)) return "已提交";
  if (["completed", "paid"].includes(claim.status)) return workflowStatusLabel("completed");
  if (["approving", "finance", "payment"].includes(claim.status)) return "已提交";
  return workflowStatusLabel(claim.status);
}

const activeApprovalStatuses = new Set(["approving", "finance", "payment"]);

export function approvalStatusLabel(claim) {
  if (["completed", "paid"].includes(claim.status)) return workflowStatusLabel("completed");
  if (activeApprovalStatuses.has(claim.status) && claim.currentNode) return claim.currentNode;
  return workflowStatusLabel(claim.status);
}

export function approvalAssigneeLabel(claim) {
  if (!activeApprovalStatuses.has(claim.status)) return "";
  const names = claim.currentApproverNames?.join("、");
  // Older backends only provide the waiting hint for assigned reviewers.
  const legacyNames = claim.currentApproverNames == null ? claim.nodeHint?.match(/^等待(.+)处理$/u)?.[1] : "";
  const assignees = names || legacyNames;
  return assignees ? "审核人：" + assignees : "";
}
