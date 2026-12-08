const id = (value) => String(value ?? "").trim();

function namespace(item) {
  return ["treeScope", "treeDepartmentId", "treeUserId", "treeViewId", "projectionRootId"]
    .map((key) => id(item?.[key]));
}

function snapshotIndex(workspace) {
  const entries = new Map();
  const visit = (categories) => (categories || []).forEach((category) => {
    if (category.canView === false) return;
    entries.set(`category:${category.id}`, category);
    visit(category.children);
  });
  visit(workspace.categories);
  (workspace.nodes || []).forEach((node) => entries.set(`task:${node.id}`, node));
  (workspace.projectionRoots || []).forEach((root) => {
    entries.set(`map:${root.id}`, { ...root, projectionRootId: root.id });
    if (root.treeScope === "department") {
      (workspace.departmentRoots || []).forEach((department) => {
        entries.set(`map:department-projection:${department.id}`, {
          ...root,
          ...department,
          treeDepartmentId: department.id,
          projectionRootId: root.id,
        });
      });
    }
  });
  return entries;
}

function parentKey(key, item) {
  if (item.parentNodeId) return `task:${item.parentNodeId}`;
  if (key.startsWith("category:") && item.parentId) return `category:${item.parentId}`;
  if (key.startsWith("task:") && item.categoryId) return `category:${item.categoryId}`;
  return "";
}

function anchorPath(index, initialKey) {
  const path = [];
  const visited = new Set();
  let key = initialKey;
  while (key) {
    const item = index.get(key);
    if (!item || visited.has(key) || item.parentHidden || item.categoryHidden) return null;
    visited.add(key);
    path.push([key, ...namespace(item), id(item.taskId), parentKey(key, item)]);
    key = parentKey(key, item);
  }
  return path;
}

function targetChanged() {
  return Object.assign(new Error("新增位置或权限已变化，已保留输入，请重新选择节点后重试"), {
    code: "QUICK_CREATE_TARGET_CHANGED",
    status: 409,
  });
}

// Compare authoritative snapshots before updating the canvas. Keeping the old
// projection on rejection keeps its temporary editor and the user's draft visible.
export function assertQuickCreatePlacement(previous, refreshed, {
  createKind, anchorKind, anchorId, payload,
}) {
  const previousIndex = snapshotIndex(previous);
  const nextIndex = snapshotIndex(refreshed);
  const anchorKey = `${anchorKind}:${id(anchorId)}`;
  const before = anchorPath(previousIndex, anchorKey);
  const after = anchorPath(nextIndex, anchorKey);
  const anchor = nextIndex.get(anchorKey);
  if (
    !before || !after || JSON.stringify(before) !== JSON.stringify(after)
    || anchor?.projectionRole === "context" || anchor?.isProjectionAncestor
    || anchor?.canView === false || anchor?.isDeleted || anchor?.enabled === false
  ) throw targetChanged();

  const parentNodeId = id(payload.parentNodeId);
  const categoryId = id(createKind === "category" ? payload.parentId : payload.categoryId);
  const rootKey = payload.treeScope === "department" && payload.treeDepartmentId
    ? `map:department-projection:${payload.treeDepartmentId}`
    : `map:${payload.projectionRootId}`;
  const container = nextIndex.get(parentNodeId
    ? `task:${parentNodeId}` : categoryId ? `category:${categoryId}` : rootKey);
  const allowed = parentNodeId
    ? container?.canCreateNode === true
    : categoryId ? container?.canManage === true
      : container?.[createKind === "category" ? "canCreateCategory" : "canCreateTask"] === true;
  if (
    !allowed || container.projectionRole === "context" || container.isProjectionAncestor
    || container.isDeleted || container.enabled === false
    || JSON.stringify(namespace(container)) !== JSON.stringify(namespace(payload))
  ) throw targetChanged();

  if (createKind === "task") {
    const capability = {
      company: "canCreateCompanyTask",
      department: "canCreateDepartmentTask",
      person: "canCreatePersonalTask",
    }[payload.originScope];
    if (!capability || refreshed.capabilities?.[capability] !== true) throw targetChanged();
  }
}

export async function createNodeWithDirectoryRetry(write, context, {
  shouldRetry,
  refreshContext,
}) {
  try {
    return await write(context);
  } catch (reason) {
    // Only this explicit rejection guarantees creation did not commit. Network
    // failures and ordinary revision conflicts must never duplicate a creation.
    if (reason?.code !== "ORG_REVISION_CONFLICT" || reason?.status !== 409 || !shouldRetry()) {
      throw reason;
    }
    const nextContext = await refreshContext();
    if (!shouldRetry() || !nextContext || ["revision", "orgRevision"].some(
      (key) => !id(nextContext[key]),
    )) throw reason;
    return write(nextContext);
  }
}
