export function upsertVersionEntity(items = [], item = null) {
  if (!item || item.id === null || item.id === undefined) return [...items];
  const index = items.findIndex((candidate) => Number(candidate.id) === Number(item.id));
  if (index < 0) return [...items, item];
  const next = [...items];
  next[index] = item;
  return next;
}

export function adjustBranchVersionCount(items = [], branchId, delta) {
  const normalizedId = Number(branchId);
  if (!Number.isFinite(normalizedId) || !delta) return [...items];
  return items.map((branch) => (
    Number(branch.id) === normalizedId
      ? { ...branch, versionCount: Math.max(0, Number(branch.versionCount || 0) + Number(delta)) }
      : branch
  ));
}

export function reuseEqualVersionCollection(current = [], incoming = []) {
  const next = Array.isArray(incoming) ? incoming : [];
  if (current === next) return current;
  if (!Array.isArray(current) || current.length !== next.length) return next;
  try {
    return JSON.stringify(current) === JSON.stringify(next) ? current : next;
  } catch {
    return next;
  }
}

export function shouldRevealVersionTreeAddition({
  addedNodeCount = 0,
  initializedWorkspaceKey = "",
  previousWorkspaceKey = "",
  viewportReady = false,
  workspaceKey = "",
} = {}) {
  return Boolean(
    workspaceKey
    && workspaceKey === previousWorkspaceKey
    && workspaceKey === initializedWorkspaceKey
    && viewportReady
    && Number(addedNodeCount) > 0
  );
}
