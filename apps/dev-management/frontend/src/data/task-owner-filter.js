export const ALL_TASK_OWNERS = "全部";

function normalizedUserId(userId) {
  return String(userId ?? "").trim();
}

export function taskOwnerFilterValue(userId) {
  const normalized = normalizedUserId(userId);
  return normalized ? `owner:${normalized}` : ALL_TASK_OWNERS;
}

export function createTaskOwnerFilterController(initialUserId) {
  let defaultApplied = Boolean(normalizedUserId(initialUserId));
  let userSelected = false;

  return {
    initialValue: taskOwnerFilterValue(initialUserId),
    applyUser(userId) {
      if (defaultApplied || userSelected) return null;
      const value = taskOwnerFilterValue(userId);
      if (value === ALL_TASK_OWNERS) return null;
      defaultApplied = true;
      return value;
    },
    markUserSelected() {
      userSelected = true;
    },
  };
}

export function buildTaskOwnerFilterOptions(employeeOptions = [], session = null) {
  const currentUserId = normalizedUserId(session?.userId);
  const options = employeeOptions.map((option) => {
    const userId = normalizedUserId(option?.value);
    const isCurrentUser = Boolean(currentUserId) && userId === currentUserId;
    return {
      ...option,
      value: `owner:${userId}`,
      label: isCurrentUser ? `我的任务（${option.label}）` : option.label,
      keywords: `员工 负责人 ${isCurrentUser ? "我的任务 " : ""}${option.keywords || ""}`,
    };
  });

  if (currentUserId && !employeeOptions.some((option) => normalizedUserId(option?.value) === currentUserId)) {
    const currentUserName = String(session?.name || "当前用户").trim() || "当前用户";
    options.unshift({
      value: taskOwnerFilterValue(currentUserId),
      label: `我的任务（${currentUserName}）`,
      keywords: `员工 负责人 我的任务 ${currentUserName} ${currentUserId}`,
    });
  }

  return [
    { value: ALL_TASK_OWNERS, label: "全部员工" },
    ...options,
  ];
}
