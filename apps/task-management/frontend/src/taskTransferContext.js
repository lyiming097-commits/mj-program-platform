// Only opt into position-level concurrency with a complete destination snapshot.
// Legacy categories keep the existing global revision contract.
export function transferDestinationVersions(destination, findNode) {
  if (destination.categoryId || destination.targetCategoryId || destination.targetType === "category") return {};
  const targetId = destination.targetNodeId
    || (destination.targetType === "task" ? destination.targetId : "");
  const ids = new Set([destination.parentNodeId, targetId].filter(Boolean).map(String));
  const versions = {};
  for (const id of ids) {
    const version = findNode(id)?.nodeVersion;
    if (!/^\d+$/.test(String(version ?? ""))) return {};
    versions[id] = version;
  }
  return { destinationNodeVersions: versions };
}

export function isTransferContextConflict(reason) {
  return [
    "REVISION_CONFLICT", "ORG_REVISION_CONFLICT", "TASK_NODE_VERSION_CONFLICT",
    "TRANSFER_TARGET_CONFLICT", "BATCH_SOURCE_TREE_CONFLICT", "DEPARTMENT_LAYOUT_CONFLICT",
    "TASK_NODE_NOT_FOUND", "TASK_NODE_FORBIDDEN", "TASK_NODE_MOVE_FORBIDDEN",
    "TASK_NODE_CREATE_FORBIDDEN", "TREE_SCOPE_MISMATCH", "DEPARTMENT_TREE_FORBIDDEN",
    "TREE_ROOT_FORBIDDEN", "VIEW_FORBIDDEN", "TREE_DEPARTMENT_NOT_FOUND", "TREE_DEPARTMENT_NOT_SELECTABLE",
  ].includes(reason?.code);
}
