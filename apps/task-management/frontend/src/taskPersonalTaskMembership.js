export function taskCreatorId(task) {
  return String(task?.createdBy ?? task?.createdByUserId ?? task?.created_by_user_id ?? "");
}

export function taskResponsibleId(task) {
  const people = task?.assignees || [];
  return String(people[0]?.userId ?? people[0]?.id ?? task?.assigneeUserIds?.[0] ?? task?.assigneeUserId ?? "");
}

export function isOwnUnifiedMemoTask(task, userId) {
  return Boolean(userId && task?.sourceViewKey === "memo" && task.originalTodoCategoryId
    && String(task.sourceUserId || "") === String(userId));
}

export function personalTaskMembership(task, mode, userId) {
  if (!userId || !task || task.isTask === false || task.isDeleted || task.isProjectionContext
    || task.detailsRedacted || task.canViewDetails === false
    || (task.sourceViewKey === "memo" && !task.originalTodoCategoryId)) return false;
  const creator = taskCreatorId(task), owner = String(userId), responsible = taskResponsibleId(task);
  if (mode === "master") return creator === owner || responsible === owner;
  if (mode === "all") return creator === owner && (!responsible || responsible === owner);
  if (mode === "incoming") return Boolean(creator && creator !== owner && responsible === owner);
  if (mode === "outgoing") return creator === owner && responsible !== owner;
  return true;
}

export function personalTaskSource(task, mode, userId) {
  if (!personalTaskMembership(task, mode, userId)) return null;
  const department = String(task.sourceDepartmentId || task.originDepartmentId || "");
  const scope = task.sourceScope || task.originScope;
  if (scope === "department" && department) return { key: `department:${department}`,
    name: task.sourceDepartmentName || task.originDepartmentName || "部门", type: "department" };
  if (mode === "incoming" && scope === "company") return { key: "company", name: "公司", type: "company" };
  const person = mode === "outgoing" ? taskResponsibleId(task) : taskCreatorId(task);
  if (!person) return { key: "unassigned", name: "未指定负责人", type: "person" };
  return { key: `person:${person}`, type: "person", name: mode === "outgoing"
    ? task.assignees?.[0]?.userName || task.assigneeUserName || person
    : task.createdByName || task.createdByUserName || person };
}
