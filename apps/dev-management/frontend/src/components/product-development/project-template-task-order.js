function taskKey(item) {
  return String(item?._uiKey || item?.taskKey || "");
}

export function reorderTemplateTasks(items, sourceKey, targetKey, placement = "before") {
  const tasks = Array.isArray(items) ? [...items] : [];
  const normalizedSourceKey = String(sourceKey || "");
  const normalizedTargetKey = String(targetKey || "");
  const sourceIndex = tasks.findIndex((item) => taskKey(item) === normalizedSourceKey);
  const targetIndex = tasks.findIndex((item) => taskKey(item) === normalizedTargetKey);
  if (
    sourceIndex < 0
    || targetIndex < 0
    || sourceIndex === targetIndex
    || !["before", "after"].includes(placement)
  ) return tasks;

  let insertionIndex = targetIndex + (placement === "after" ? 1 : 0);
  const [moved] = tasks.splice(sourceIndex, 1);
  if (sourceIndex < insertionIndex) insertionIndex -= 1;
  tasks.splice(Math.max(0, Math.min(insertionIndex, tasks.length)), 0, moved);
  return tasks;
}
