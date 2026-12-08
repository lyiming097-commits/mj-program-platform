export function projectTaskCreateDraft(project, stage, stageIndex, defaults = {}) {
  return {
    name: "",
    detail: "",
    progress: "",
    assigneeUserId: "",
    owner: "",
    due: stage?.plannedDue || (stageIndex === 0 ? "" : project?.due) || "",
    status: defaults.status || "",
    risk: defaults.risk || "",
  };
}

export function projectTaskCreateTitleError(name) {
  const title = String(name || "").trim();
  if (!title) return "请填写任务标题";
  return title.length > 255 ? "任务标题不能超过 255 个字符" : "";
}

export function projectTaskCreateSortOrder(tasks, stageId) {
  return (tasks || []).filter((task) => Number(task.stageId) === Number(stageId))
    .reduce((maximum, task) => Math.max(maximum, Number(task.sortOrder ?? -1)), -1) + 1;
}
