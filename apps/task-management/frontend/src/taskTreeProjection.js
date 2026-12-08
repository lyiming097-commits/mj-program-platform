import {
  buildTaskTreeIndexes,
  normalizeTreeScope,
  taskTreeKey,
} from "./taskApi.js";

function projectionScope(view) {
  return view === "personal" || view === "person" || /^custom:\d+$/.test(String(view))
    ? "personal" : view;
}

function localProjectionRootId(view) {
  const scope = projectionScope(view);
  if (scope === "personal" || scope === "others") return "scope-root:personal";
  return scope ? `scope-root:${scope}` : "";
}

function belongsToProjection(item, view) {
  const scopes = item?.viewScopes;
  return !Array.isArray(scopes) || scopes.includes(projectionScope(view));
}

function valuesOf(items) {
  if (items instanceof Map) return [...items.values()];
  if (Array.isArray(items)) return items;
  if (items && typeof items === "object") return Object.values(items);
  return [];
}

function resolveTask(tasks, taskId) {
  const normalizedTaskId = String(taskId ?? "").trim();
  if (tasks instanceof Map) {
    return tasks.get(normalizedTaskId)
      || [...tasks.values()].find((task) => String(task?.id ?? "") === normalizedTaskId)
      || null;
  }
  if (Array.isArray(tasks)) {
    return tasks.find((task) => String(task?.id ?? "") === normalizedTaskId) || null;
  }
  if (String(tasks?.id ?? "") === normalizedTaskId) return tasks;
  return tasks?.[normalizedTaskId] || null;
}

/**
 * Compose a canvas row without confusing its occurrence ID with the shared
 * TaskItem ID. Existing canvas code can continue using `id`, `parentId`,
 * `canMove`, and `canDelete`; task detail actions must use `taskId`.
 */
export function composeTaskTreeNode(node, tasks) {
  if (!node?.id || !node?.taskId) return null;
  const nodeId = String(node.id);
  const taskId = String(node.taskId);
  const task = resolveTask(tasks, taskId);
  if (!task) return null;
  const detailsRedacted = node.detailsRedacted === true || task.detailsRedacted === true;
  const isProjectionAncestor = node.isProjectionAncestor === true
    || task.isProjectionAncestor === true;
  const projectionRole = (
    node.projectionRole === "context"
      || task.projectionRole === "context"
      || isProjectionAncestor
  ) ? "context" : "direct";
  const canViewDetails = !detailsRedacted
    && node.canViewDetails !== false
    && task.canViewDetails !== false;
  const canEditTask = canViewDetails
    && node.canEditTask === true
    && task.canEditTask !== false
    && task.canEdit !== false;
  const canMoveNode = node.canMoveNode === true && projectionRole !== "context";
  const canRemoveNode = node.canRemoveNode === true && projectionRole !== "context";
  const canCreateNode = node.canCreateNode === true && projectionRole !== "context";
  const canDeleteTask = canViewDetails
    && node.isOriginal === true
    && task.canDeleteTask === true;
  const isLegacyNode = node.isLegacyNode === true
    || node.legacyNode === true
    || node.legacy === true;
  return {
    ...task,
    id: nodeId,
    nodeId,
    taskId,
    task,
    displayType: node.displayType || "task",
    isReference: node.isReference === true,
    isOriginal: node.isOriginal === true,
    legacyCategoryId: node.legacyCategoryId || "",
    canConvertNode: node.canConvertNode === true,
    canManage: canEditTask,
    parentNodeId: node.parentNodeId,
    parentId: node.parentNodeId,
    categoryId: node.categoryId,
    // Category placement belongs to this occurrence. Falling back to a
    // TaskItem's legacy category would leak another occurrence's structure.
    categoryName: node.categoryName || "",
    hasCategory: node.hasCategory,
    categoryHidden: node.categoryHidden,
    treeScope: node.treeScope,
    treeDepartmentId: node.treeDepartmentId,
    treeDepartmentName: node.treeDepartmentName,
    treeUserId: node.treeUserId,
    treeViewId: node.treeViewId,
    treeUserName: node.treeUserName,
    treeKey: node.treeKey || taskTreeKey(node),
    projectionRootId: node.projectionRootId,
    sortOrder: node.sortOrder,
    // `version` remains the business record version for existing detail saves.
    // Node mutations must explicitly send `nodeVersion`.
    version: task.version,
    taskVersion: task.version,
    nodeVersion: node.version,
    nodeCreatedAt: node.createdAt,
    nodeUpdatedAt: node.updatedAt,
    positionLabel: node.positionLabel,
    pathText: node.pathText,
    pathLabels: node.pathLabels,
    viewScopes: node.viewScopes ?? task.viewScopes,
    directViewScopes: node.directViewScopes ?? task.directViewScopes,
    ancestorViewScopes: node.ancestorViewScopes ?? task.ancestorViewScopes,
    projectionRole,
    isProjectionAncestor,
    detailsRedacted,
    canViewDetails,
    canEditTask,
    canMoveNode,
    canRemoveNode,
    canCreateNode,
    canDeleteTask,
    permissionLevel: ["view", "manage"].includes(node.permissionLevel)
      ? node.permissionLevel
      : "none",
    aclVisible: node.aclVisible === true ? true : node.aclVisible === false ? false : null,
    directPermissions: node.aclVisible === true && Array.isArray(node.directPermissions)
      ? node.directPermissions
      : [],
    effectivePermissions: node.aclVisible === true && Array.isArray(node.effectivePermissions)
      ? node.effectivePermissions
      : [],
    permissions: node.permissions,
    nodePermissions: node.permissions,
    isLegacyNode,
    legacyNode: isLegacyNode,
    legacy: isLegacyNode,
    // Transitional aliases consumed by the current mind-map components.
    canEdit: canEditTask,
    canMove: canMoveNode,
    canDelete: canDeleteTask,
  };
}

export function composeTaskTreeNodes(tasks = [], nodes = []) {
  const tasksById = tasks instanceof Map
    ? tasks
    : buildTaskTreeIndexes(tasks, []).tasksById;
  return valuesOf(nodes)
    .map((node) => composeTaskTreeNode(node, tasksById))
    .filter(Boolean);
}

export function taskNodeBelongsToProjection(node, view, options = {}) {
  if (!node) return false;
  const scope = projectionScope(view);
  if (Array.isArray(node.viewScopes)) return node.viewScopes.includes(scope);

  const requestedTreeKey = String(options.treeKey || "").trim();
  if (requestedTreeKey) return taskTreeKey(node) === requestedTreeKey;
  if (!options.strictTreeScope) return true;

  const nodeScope = normalizeTreeScope(node.treeScope);
  const normalizedNodeScope = nodeScope === "person" ? "personal" : nodeScope;
  if (normalizedNodeScope && normalizedNodeScope !== scope) return false;
  if (scope === "department" && options.departmentId && node.treeDepartmentId) {
    return String(node.treeDepartmentId) === String(options.departmentId);
  }
  if (scope === "personal" && options.userId && node.treeUserId) {
    return String(node.treeUserId) === String(options.userId);
  }
  return true;
}

export function projectTaskNodesForView(tasks, nodes, view, options = {}) {
  const projectedNodes = valuesOf(nodes)
    .filter((node) => taskNodeBelongsToProjection(node, view, options));
  return composeTaskTreeNodes(tasks, projectedNodes)
    .map((taskNode) => readonlyTaskProjection(taskNode, view));
}

export function buildProjectedTaskTreeState(tasks, nodes, view, options = {}) {
  const projectedNodes = valuesOf(nodes)
    .filter((node) => taskNodeBelongsToProjection(node, view, options));
  const indexes = buildTaskTreeIndexes(tasks, projectedNodes);
  return {
    tasks: valuesOf(tasks),
    nodes: projectedNodes,
    renderedNodes: composeTaskTreeNodes(indexes.tasksById, projectedNodes)
      .map((taskNode) => readonlyTaskProjection(taskNode, view)),
    ...indexes,
  };
}

export function isProjectionContext(item, view) {
  if (!item) return false;
  if (item.detailsRedacted === true || item.canViewDetails === false) return true;
  if (item.projectionRole === "direct") return false;
  if (
    item.projectionRole === "context"
    || item.isProjectionAncestor === true
  ) return true;

  const scope = projectionScope(view);
  const directScopes = item.directViewScopes;
  const ancestorScopes = item.ancestorViewScopes;
  return Array.isArray(ancestorScopes)
    && ancestorScopes.includes(scope)
    && (!Array.isArray(directScopes) || !directScopes.includes(scope));
}

function readonlyTaskProjection(task, view) {
  const contextOnly = isProjectionContext(task, view);
  if (!contextOnly) return task;
  return {
    ...task,
    isProjectionContext: true,
    canEdit: false,
    canEditTask: false,
    canMove: false,
    canMoveNode: false,
    canDelete: false,
    canDeleteTask: false,
    canRemoveNode: false,
    canCreateNode: false,
    permissionLevel: "none",
    aclVisible: false,
    directPermissions: [],
    effectivePermissions: [],
  };
}

function readonlyCategoryProjection(category, view) {
  const contextOnly = isProjectionContext(category, view);
  if (!contextOnly) return category;
  return {
    ...category,
    isProjectionContext: true,
    canManage: false,
  };
}

export function projectTasksForView(tasks, view) {
  return (tasks || [])
    .filter((task) => belongsToProjection(task, view))
    .map((task) => readonlyTaskProjection(task, view));
}

function flattenCategories(nodes, output = []) {
  (nodes || []).forEach((category) => {
    if (!category || category.canView === false) return;
    output.push(category);
    flattenCategories(category.children || [], output);
  });
  return output;
}

function categoryIdsRequiredByProjection(categories, tasks, view) {
  const rows = flattenCategories(categories);
  const byId = new Map(rows.map((category) => [category.id, category]));
  const required = new Set();

  const includeAncestors = (value) => {
    let categoryId = String(value || "");
    const visited = new Set();
    while (categoryId && !visited.has(categoryId)) {
      visited.add(categoryId);
      const category = byId.get(categoryId);
      if (!category) break;
      required.add(category.id);
      categoryId = String(category.parentId || "");
    }
  };

  (tasks || []).forEach((task) => includeAncestors(task?.categoryId));
  const scope = projectionScope(view);
  rows.forEach((category) => {
    if (Array.isArray(category.directViewScopes) && category.directViewScopes.includes(scope)) {
      includeAncestors(category.id);
    }
  });
  return required;
}

/**
 * The API returns an authorized, scope-specific projection. This final UI
 * projection keeps the writable local taxonomy while pruning unrelated
 * projected branches from department and personal maps.
 */
export function projectCategoriesForView(categories, tasks, view) {
  const scope = projectionScope(view);
  const required = categoryIdsRequiredByProjection(categories, tasks, scope);
  const writableRootId = localProjectionRootId(scope);

  const visit = (nodes) => (nodes || []).flatMap((source) => {
    if (!source || source.canView === false) return [];
    const inScope = belongsToProjection(source, scope);
    const localCategory = source.projectionRootId === writableRootId;
    const keep = scope === "company"
      || localCategory
      || required.has(source.id);
    if (!keep || !inScope) return [];

    const category = readonlyCategoryProjection(source, scope);
    return [{
      ...category,
      children: visit(source.children || []),
    }];
  });

  return visit(categories);
}
