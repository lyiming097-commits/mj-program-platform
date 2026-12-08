function normalizedText(value) {
  return String(value ?? "").trim();
}

export function resolveRequirementCreatorDisplay(item = {}, directoryEmployee = null) {
  const userId = normalizedText(item?.createdByUserId);
  const snapshotName = normalizedText(item?.createdBy);
  if (snapshotName && snapshotName !== userId) return snapshotName;

  const directoryName = normalizedText(directoryEmployee?.rawName)
    || normalizedText(directoryEmployee?.name);
  return directoryName || snapshotName || userId || "未知创建人";
}
