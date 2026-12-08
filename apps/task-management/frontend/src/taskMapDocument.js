// Display adapters are ephemeral. Text nodes never become persisted tasks.
export const mapPositionId = (mapId, nodeId) => `map:${mapId}:${nodeId}`;
export const mapTextId = (mapId, nodeId) => `text:${mapId}:${nodeId}`;

const contextErrorCodes = new Set(["MAP_REVISION_CONFLICT", "MAP_NODE_VERSION_CONFLICT", "MAP_REVISION_REQUIRED",
  "MAP_POSITION_REQUIRED", "MAP_NOT_FOUND", "MAP_FORBIDDEN", "MAP_TASK_FORBIDDEN"]);
export const isMapContextError = (reason) => contextErrorCodes.has(reason?.code);

export function parseMapPosition(value) {
  const match = /^(?:map|text):([0-9a-f-]{36}):(.+)$/.exec(String(value || ""));
  return match ? { mapId: match[1], nodeId: match[2] } : null;
}

export function materializeMap(map) {
  const tasks = new Map((map.tasks || []).map(task => [String(task.id), task]));
  const nodes = materializeMapNodes(map, tasks);
  return { tasks: [...tasks.values()], nodes };
}

function materializeMapNodes(map, tasks) {
  const nodes = [];
  const rootId = map.document.rootId;
  const scope = map.scope === "person" ? "personal" : map.scope;
  const projectionScope = map.projectionScope || scope;
  const namespace = { treeScope: map.scope, treeDepartmentId: map.departmentId || "",
    treeUserId: map.ownerUserId || "", treeViewId: map.viewId || "",
    projectionRootId: map.scope === "person" ? "scope-root:personal" : `scope-root:${map.scope}`,
    viewScopes: [projectionScope], directViewScopes: [projectionScope] };
  map.document.nodes.forEach((row, sortOrder) => {
    if (row.id === rootId) return;
    const permissions = map.nodeCapabilities?.[row.id] || {};
    const text = row.type === "text";
    const taskId = text ? mapTextId(map.id, row.id) : String(row.taskId);
    if (text) tasks.set(taskId, { id: taskId, isTask: false, content: row.text, version: row.version || 1,
      canEdit: permissions.canEditText === true, canEditTask: permissions.canEditText === true,
      canViewDetails: true, canDeleteTask: false, ...namespace });
    else if (!tasks.has(taskId)) tasks.set(taskId, { id: taskId, isTask: true, content: "无权查看的任务",
      detailsRedacted: true, isProjectionAncestor: true, canEditTask: false, canDeleteTask: false,
      canViewDetails: false, version: 0 });
    nodes.push({ id: mapPositionId(map.id, row.id), taskId, type: row.type,
      mapId: map.id, documentNodeId: row.id,
      parentNodeId: row.parentId === rootId ? "" : mapPositionId(map.id, row.parentId),
      displayType: text ? "label" : "task", isOriginal: row.type === "task", isReference: row.type === "reference",
      version: row.version || 1, sortOrder, ...namespace, ...permissions,
      canEditTask: text ? permissions.canEditText === true : permissions.canEditTask === true,
      canConvertNode: permissions.canConvertNode ?? (permissions.canMoveNode === true
        && (text || row.type === "reference" || permissions.canDeleteTask === true)),
      permissionLevel: map.canManage ? "manage" : "view",
    });
  });
  return nodes;
}

export function mapTimelineVersion(map, tasks = new Map((map.tasks || []).map(task => [String(task.id), task]))) {
  return { mapId: map.id, effectiveDate: map.kind === "daily" ? map.effectiveDate : "0001-01-01",
    version: map.revision, dateOnly: map.kind === "daily", dailyArrangement: map.kind === "daily",
    sharedTree: map.kind !== "daily", taskPlacements: [], taskCategories: [],
    categories: map.document.nodes.filter(row => row.id !== map.document.rootId).map((row, sortOrder) => ({
      id: mapPositionId(map.id, row.id), name: row.type === "text" ? row.text : tasks.get(String(row.taskId))?.content || "无权查看的任务",
      parentId: row.parentId === map.document.rootId ? "" : mapPositionId(map.id, row.parentId),
      parentTaskId: "", sortOrder, ...(row.type !== "text" ? { contentTaskId: String(row.taskId), displayType: "task" } : {}),
      isOriginal: row.type === "task", ...(row.meta?.defaultRole ? { defaultRole: row.meta.defaultRole } : {}),
    })) };
}

export function materializeWorkspace(payload) {
  if (!Array.isArray(payload?.taskMapDocuments)) return payload;
  const mapIds = new Set(payload.taskMapDocuments.map(map => map.id));
  const result = { ...payload, tasks: (payload.tasks || []).filter(task => !String(task.id).startsWith("text:")
      || !mapIds.has(parseMapPosition(task.id)?.mapId)),
    nodes: (payload.nodes || []).filter(node => !mapIds.has(node.mapId || parseMapPosition(node.id)?.mapId)) };
  const tasks = new Map(result.tasks.map(task => [String(task.id), task]));
  const daily = [], collection = [], memos = [];
  // Task content is shared by every dated occurrence. Index it once before
  // rendering so document order cannot choose stale titles, and long date
  // histories do not copy the complete task table once per document.
  for (const rawMap of payload.taskMapDocuments) {
    for (const task of rawMap.tasks || []) {
      if (!tasks.has(String(task.id)) || Number(task.version) > Number(tasks.get(String(task.id)).version)) tasks.set(String(task.id), task);
    }
  }
  for (const map of payload.taskMapDocuments) {
    if (map.kind === "tree") {
      result.nodes.push(...materializeMapNodes(map, tasks));
    } else {
      if (map.kind === "daily") daily.push(mapTimelineVersion(map, tasks));
      else if (map.kind === "memo") {
        const version = mapTimelineVersion(map, tasks);
        const rootId = mapPositionId(map.id, map.document.rootId);
        memos.push({ ...version, categories: [{ id: rootId, name: "备忘录", parentId: "", parentTaskId: "",
          defaultRole: "memo", sortOrder: 2147483647 },
          ...version.categories.map(row => ({ ...row, parentId: row.parentId || rootId }))] });
      } else if (map.kind === "collection") collection.push(mapTimelineVersion(map, tasks));
    }
  }
  if (payload.documentStorageVersion >= 1) {
    result.todoTimelineVersions = daily;
    const shared = collection[0] || { effectiveDate: "0001-01-01", version: 0, sharedTree: true,
      categories: [], taskPlacements: [], taskCategories: [] };
    result.personalCollectionVersions = [{ ...shared, categories: [...shared.categories, ...memos.flatMap(row => row.categories)],
      version: shared.version + memos.reduce((total, row) => total + row.version, 0) }];
    result.personalDailyArrangements = true;
  }
  result.tasks = [...tasks.values()];
  result.nodeCount = result.nodes.length;
  result.taskCount = result.tasks.filter(task => task.isTask !== false).length;
  return result;
}

export function mapWriteContext(workspace) {
  if (!workspace?.documentStorageVersion) return {};
  return { documentStorageVersion: workspace.documentStorageVersion,
    mapVersions: Object.fromEntries((workspace.taskMapDocuments || []).map(map => [map.id, map.revision])),
    taskVersions: Object.fromEntries((workspace.tasks || []).filter(task => task.isTask !== false).map(task => [task.id, task.version])) };
}

export function personalConversionDocuments(workspace, receipt, authorizedRevision) {
  const base = Number(authorizedRevision);
  if (!Number.isSafeInteger(base) || base < 1 || Number(workspace.revision) !== base
    || Number(receipt.revision) !== base + 1 || !workspace.orgRevision
    || String(receipt.orgRevision) !== String(workspace.orgRevision) || receipt.replayed
    || receipt.automaticAcceptances?.length || receipt.poolChanged
    || !receipt.mapVersions || !Array.isArray(receipt.taskMapDocuments) || !receipt.nodeIds?.length) return null;

  const changed = new Map(receipt.taskMapDocuments.map(map => [map.id, map]));
  const previous = new Map(workspace.taskMapDocuments.map(map => [map.id, map]));
  const current = previous.get(receipt.mapId);
  const updated = changed.get(receipt.mapId);
  if (!current || !updated) return null;
  if (receipt.taskMapDocuments.some(map => !previous.has(map.id) && map.scope === "person"
    && map.ownerUserId === current.ownerUserId && ["daily", "collection", "memo"].includes(map.kind))) return null;
  const deleted = new Set((receipt.deletedTaskIds || []).map(String));
  const affected = new Set(deleted);
  const selected = new Set(receipt.nodeIds);
  const before = new Map(current.document.nodes.map(node => [node.id, node]));
  const after = new Map(updated.document.nodes.map(node => [node.id, node]));
  for (const id of receipt.nodeIds) {
    const oldNode = before.get(id), newNode = after.get(id);
    if (!oldNode || !newNode) return null;
    if (oldNode.type === "task" && newNode.type === "text" && !deleted.has(String(oldNode.taskId))) return null;
    if (oldNode.taskId) affected.add(String(oldNode.taskId));
    if (newNode.taskId) affected.add(String(newNode.taskId));
  }
  const documents = [];
  for (const [id, map] of previous) {
    if (Object.hasOwn(receipt.mapVersions, id)) {
      const next = changed.get(id);
      if (!next || next.scope !== map.scope || next.kind !== map.kind || next.ownerUserId !== map.ownerUserId
        || next.effectiveDate !== map.effectiveDate || next.canManage !== map.canManage
        || Number(next.revision) !== Number(receipt.mapVersions[id]) || Number(next.revision) !== Number(map.revision) + 1) return null;
      const previousNodes = map.document.nodes;
      const nextNodes = next.document.nodes;
      if (previousNodes.length !== nextNodes.length || map.document.rootId !== next.document.rootId) return null;
      for (const [index, node] of previousNodes.entries()) {
        const updatedNode = nextNodes[index];
        if (node.id !== updatedNode.id || node.parentId !== updatedNode.parentId) return null;
        if ((id === receipt.mapId && selected.has(node.id)) || deleted.has(String(node.taskId))) continue;
        if (node.type !== updatedNode.type || node.taskId !== updatedNode.taskId || node.text !== updatedNode.text
          || Number(node.version || 1) !== Number(updatedNode.version || 1)) return null;
      }
      documents.push({ ...next, tasks: [] });
    } else {
      if (deleted.size && map.document.nodes.some(node => deleted.has(String(node.taskId)))) return null;
      documents.push(map);
    }
  }
  const taskIds = new Set();
  for (const map of documents) {
    for (const node of map.document.nodes) {
      if (node.taskId && affected.has(String(node.taskId))) taskIds.add(String(node.taskId));
    }
  }
  if ([...deleted].some(id => taskIds.has(id))) return null;
  return { documents, changed: documents.filter(map => Object.hasOwn(receipt.mapVersions, map.id)), affected, deleted, taskIds };
}

export function advanceMapClipboard(clipboard, response = {}) {
  const mapVersions = response.mapVersions || {};
  const nodeVersions = response.sourceNodeVersions || {};
  const update = source => ({ ...source,
    sourceNodeVersion: nodeVersions[source.sourceNodeId] ?? source.sourceNodeVersion,
    ...(source.sourceMapVersions ? { sourceMapVersions: Object.fromEntries(
      Object.entries(source.sourceMapVersions).map(([id, version]) => [id,
        Math.max(Number(version), Number(mapVersions[id] ?? version))])) } : {}) });
  return { ...update(clipboard), ...(clipboard.sources ? { sources: clipboard.sources.map(update) } : {}) };
}

const documentMethods = new Set(["createTask", "createCategory", "createTodoCategory", "updateCategory", "updateTodoCategory",
  "moveTaskNode", "moveTask", "batchTransferTreeNodes", "referenceAcrossViews", "moveTodoTimelineNodes", "actOnTodoTimelineNodes",
  "createTaskNode", "createTaskReference", "groupSelectedNodes", "convertSelectedNodes", "removeTaskNodes", "deleteSelectedNodes",
  "removeTaskNode", "deleteTaskNode", "deleteTodoCategory", "deleteCategory", "setNodePresentation", "deleteTask", "changeTaskPool"]);

export function mapCommandRequest(method, args, workspace) {
  if (method === "changeTaskPool" && args[0]?.action === "seen") return null;
  if (!workspace?.documentStorageVersion || (!documentMethods.has(method)
    && !(method === "updateTask" && parseMapPosition(args[0])))) return null;
  const sourceContexts = args.filter(value => value && typeof value === "object" && !Array.isArray(value));
  const sourceMaps = Object.assign({}, ...sourceContexts.map(value => value.sourceMapVersions || {}));
  const sourceTasks = Object.assign({}, ...sourceContexts.map(value => value.sourceTaskVersions || {}));
  const explicit = sourceContexts.findLast(value => value.documentStorageVersion || value.mapVersions) || {};
  const current = mapWriteContext(workspace);
  return { route: "task-maps", payload: { method, args, orgRevision: workspace.orgRevision,
    context: { ...explicit, ...current, orgRevision: workspace.orgRevision,
      mapVersions: { ...sourceMaps, ...explicit.mapVersions, ...current.mapVersions },
      taskVersions: { ...sourceTasks, ...current.taskVersions, ...explicit.taskVersions } } } };
}

export function adaptMapResponse(response, method, args) {
  const maps = response.taskMapDocuments || [];
  const map = maps.find(item => item.id === response.mapId);
  const row = map?.document.nodes.find(item => item.id === response.nodeIds?.[0]);
  const materialized = materializeWorkspace({ ...response, documentStorageVersion: 1 });
  const result = { ...response, timelineVersions: materialized.todoTimelineVersions,
    personalCollectionVersions: materialized.personalCollectionVersions };
  const spec = args.find(value => value && typeof value === "object" && !Array.isArray(value)) || {};
  const sources = spec.sources || (Array.isArray(args[0]) ? args[0] : []);
  result.roots = (response.nodeIds || []).flatMap(nodeId => {
    const node = map?.document.nodes.find(value => value.id === nodeId);
    if (!node) return [];
    const source = sources.find(value => parseMapPosition(value.id)?.nodeId === nodeId);
    return [{ id: mapPositionId(map.id, nodeId), kind: map.kind === "tree" || node.type !== "text" ? "task" : "category",
      ...(source ? { sourceKind: source.kind, sourceId: source.id } : {}) }];
  });
  result.nodeId = result.roots[0]?.id;
  result.timelineVersion = materialized.todoTimelineVersions?.find(value => value.mapId === map?.id);
  result.reloadWorkspace = ["convert", "delete", "delete-selection"].includes(spec.action)
    || ["convertSelectedNodes", "setNodePresentation", "deleteTask", "deleteSelectedNodes"].includes(method);
  if (row) {
    const id = mapPositionId(map.id, row.id);
    const text = row.type === "text";
    const item = text ? { id: map.kind === "tree" ? mapTextId(map.id, row.id) : id,
      name: row.text, content: row.text, isTask: false, version: row.version || 1,
      canEditTask: map.nodeCapabilities?.[row.id]?.canEditText === true,
      canEdit: map.nodeCapabilities?.[row.id]?.canEditText === true, canViewDetails: true }
      : (response.tasks || map.tasks || []).find(task => String(task.id) === String(row.taskId));
    if (item && (["createTask", "createCategory", "createTodoCategory", "updateTask", "updateTodoCategory", "updateCategory"].includes(method))) result.item = item;
    result.node = { id, taskId: item?.id || row.taskId, version: row.version || 1 };
    result.documentPositionId = id;
  }
  return result;
}
