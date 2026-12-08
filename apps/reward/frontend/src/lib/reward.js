export const WORKFLOW_STATES = [
  { value: "approval", label: "奖励审批中" },
  { value: "material_revision", label: "待补充材料" },
  { value: "execution", label: "奖励执行中" },
  { value: "confirmation", label: "奖励待确认" },
  { value: "completed", label: "完成归档" },
  { value: "rejected", label: "审批未通过" },
];

export const WORKFLOW_STEPS = [
  { id: "raise", number: "01", label: "申请奖励" },
  { id: "approval", number: "02", label: "奖励审批" },
  { id: "execution", number: "03", label: "奖励执行" },
  { id: "confirmation", number: "04", label: "奖励确认" },
  { id: "completed", number: "05", label: "完成归档" },
];

export const ACTION_META = {
  approve: {
    label: "审批通过",
    title: "提交审批结果",
    submitLabel: "确认通过",
    fieldLabel: "审批意见",
  },
  approve_and_add_approver: {
    label: "通过并加签",
    title: "通过并增加审批人",
    submitLabel: "通过并加签",
    fieldLabel: "加签原因",
    requiresContent: true,
    employeeField: "approverUserId",
    employeeLabel: "新增审批人",
  },
  return_materials: {
    label: "退回补料",
    title: "退回补充材料",
    submitLabel: "确认退回",
    fieldLabel: "退回原因",
    requiresContent: true,
  },
  reject: {
    label: "审批不通过",
    title: "审批不通过",
    submitLabel: "确认不通过",
    fieldLabel: "不通过原因",
    requiresContent: true,
    destructive: true,
  },
  request_additional_approval: {
    label: "增加审批人",
    title: "增加补充审批",
    submitLabel: "返回审批步骤",
    fieldLabel: "补审原因",
    requiresContent: true,
    employeeField: "approverUserId",
    employeeLabel: "新增审批人",
  },
  transfer_execution: {
    label: "转交执行",
    title: "转交奖励执行",
    submitLabel: "确认转交",
    fieldLabel: "转交原因",
    requiresContent: true,
    employeeField: "executorUserId",
    employeeLabel: "新执行人",
  },
  complete_execution: {
    label: "执行完成",
    title: "提交执行结果",
    submitLabel: "提交奖励确认",
    fieldLabel: "执行说明",
    requiresContent: true,
  },
  confirm_implementation: {
    label: "确认已落实",
    title: "确认奖励落实",
    submitLabel: "确认并完成归档",
    fieldLabel: "确认说明",
  },
  return_to_execution: {
    label: "尚未落实",
    title: "退回重新执行",
    submitLabel: "退回执行步骤",
    fieldLabel: "未落实原因",
    requiresContent: true,
  },
  resubmit_materials: {
    label: "补充材料",
    title: "补充奖励材料",
    submitLabel: "重新提交材料",
  },
};

export function normalizeEmployee(row = {}) {
  const userId = String(row.userId ?? row.id ?? "").trim();
  const name = String(row.rawName ?? row.name ?? row.displayName ?? userId).trim() || userId;
  const departmentNames = [...new Set([
    ...(Array.isArray(row.departmentNames) ? row.departmentNames : []),
    ...(Array.isArray(row.departments) ? row.departments.map((department) => department?.rawName ?? department?.name) : []),
    row.departmentName,
  ].map((value) => String(value || "").trim()).filter(Boolean))];
  return {
    userId,
    name,
    departmentNames,
    departmentName: departmentNames.join(" / "),
    avatarUrl: String(row.avatarUrl ?? row.avatar ?? "").trim(),
  };
}

export function employeeOptions(rows = []) {
  return rows.map(normalizeEmployee).filter((row) => row.userId).map((row) => ({
    value: row.userId,
    label: row.departmentName ? `${row.name} · ${row.departmentName}` : row.name,
  }));
}

export function formatDateTime(value) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false,
  }).format(date).replaceAll("/", "-");
}

function hasRoundAction(records, action, approvalRound) {
  const expectedRound = Number(approvalRound || 0);
  return records.some((record) => (
    record?.action === action && Number(record?.approvalRound || 0) === expectedRound
  ));
}

export function workflowStepPresentation(application = {}, records = []) {
  const state = application?.workflowState;
  const safeRecords = Array.isArray(records) ? records : [];
  const approvalRound = Number(application?.approvalRound || 1);
  const materialVersion = Number(application?.materialVersion || 1);
  const executionRound = Number(application?.executionRound || 1);
  const isSupplementalApproval = state === "approval"
    && (
      hasRoundAction(safeRecords, "execution_approval_added", approvalRound)
      || approvalRound > materialVersion
    );
  const isResubmittedApproval = state === "approval"
    && !isSupplementalApproval
    && (
      hasRoundAction(safeRecords, "materials_resubmitted", approvalRound)
      || materialVersion > 1
    );

  let currentIndex = 0;
  let currentStatus = "current";
  let currentText = "当前节点";
  const pendingText = {};

  if (state === "approval") {
    currentIndex = 1;
    currentText = isSupplementalApproval
      ? "补充审批中"
      : isResubmittedApproval ? "重新审批中" : "审批中";
    if (isSupplementalApproval) pendingText[2] = "待继续执行";
  } else if (state === "material_revision") {
    currentIndex = 0;
    currentStatus = "warning";
    currentText = "待补充材料";
    pendingText[1] = "待重新审批";
  } else if (state === "execution") {
    currentIndex = 2;
    currentStatus = executionRound > 1 ? "warning" : "current";
    currentText = executionRound > 1 ? "待重新执行" : "执行中";
    if (executionRound > 1) pendingText[3] = "待再次确认";
  } else if (state === "confirmation") {
    currentIndex = 3;
    currentText = executionRound > 1 ? "待再次确认" : "待确认";
  } else if (state === "completed") {
    currentIndex = 4;
  } else if (state === "rejected") {
    currentIndex = 1;
    currentStatus = "rejected";
    currentText = "未通过";
  }

  return WORKFLOW_STEPS.map((step, index) => {
    if (state === "completed") {
      return {
        ...step,
        status: "done",
        statusText: index === currentIndex ? "已归档" : "已完成",
        isCurrent: index === currentIndex,
      };
    }

    const status = index < currentIndex
      ? "done"
      : index === currentIndex ? currentStatus : "pending";
    return {
      ...step,
      status,
      statusText: index < currentIndex
        ? "已完成"
        : index === currentIndex ? currentText : pendingText[index] || "未开始",
      isCurrent: index === currentIndex,
    };
  });
}

export function statusTone(state) {
  if (state === "completed") return "success";
  if (state === "rejected") return "danger";
  if (state === "material_revision") return "warning";
  return "active";
}

export function approvalStatusTone(status) {
  if (status === "approved") return "success";
  if (status === "rejected") return "danger";
  if (status === "returned") return "warning";
  return "active";
}

export function normalizeRewardCategory(row = {}) {
  return {
    id: Number(row.id || 0),
    name: String(row.name || "").trim(),
    sortOrder: Number(row.sortOrder || 0),
    usageCount: Number(row.usageCount || 0),
  };
}
