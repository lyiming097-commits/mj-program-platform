const clone = (value) => JSON.parse(JSON.stringify(value));

function independentCopyPreview(node) {
  if (node.kind !== "task" || node.displayType === "label" || node.isTask === false) return node;
  // A fresh task only inherits its title/body. Do not spread source task data:
  // nested task snapshots, identity and future metadata must not leak into a
  // new unassigned task while the server is creating it.
  const item = {};
  for (const key of ["kind", "displayType", "isTask", "title", "content", "detailHtml", "detailText",
    "side", "direction", "timelineProjection", "timelineType", "timelineDate",
    "timelineMonthKey", "timelineTaskGroup"]) {
    if (Object.hasOwn(node, key)) item[key] = node[key];
  }
  return { ...item, isOriginal: true, isReference: false,
    acceptanceState: "unassigned", workflowState: "unassigned", workflowStage: "processing",
    scheduleState: "not_started", startDate: "", estimatedCompletionDate: "", endedAt: "",
    owner: "待分配", person: "", ownerType: "employee", assigneeUserId: "", assigneeUserName: "",
    assigneeDepartmentId: "", assigneeDepartmentName: "", assigneeUserIds: [], assignees: [],
    participantUserIds: [], participants: [], taskLabels: [], planningHorizon: "short" };
}

export function retryableTreeError(reason) {
  const status = Number(reason?.status || reason?.statusCode || 0);
  if (status) return [408, 429, 500, 502, 503, 504].includes(status);
  return reason?.name === "TypeError" && /fetch|network|load failed/i.test(reason.message || "")
    || /请求超时|网络连接|网络异常/.test(reason?.message || "");
}

// Keep the first request immutable. A response lost after commit is retried
// with the same UUID and bytes; a failed refresh never repeats the mutation.
export function createTreeCommand(send, operationId = globalThis.crypto.randomUUID()) {
  let request = null;
  let response = null;
  let failure = null;
  return {
    operationId,
    get submitted() { return request !== null; },
    get committed() { return response !== null; },
    get failure() { return failure; },
    get result() { return response; },
    async request(route, payload) {
      request ||= { operationId, route, payload: clone(payload) };
      if (request.route !== route) throw new Error("一次排队操作只能提交一个结构变更");
      return this.resume();
    },
    async resume() {
      if (response !== null) return response;
      if (!request) throw new Error("节点或落点已变化，请撤去预览后重新操作");
      try { response = await send(clone(request)); failure = null; return response; }
      catch (reason) { failure = reason; throw reason; }
    },
  };
}

export function treePreviewRoots(tree, sourceIds) {
  const wanted = new Set(sourceIds);
  const result = [];
  function visit(node) {
    if (!node) return;
    if (wanted.has(node.id) || wanted.has(node.sourceId)) { result.push(clone(node)); return; }
    (node.children || []).forEach(visit);
  }
  visit(tree);
  return result;
}

export function projectTreeOperations(tree, operations) {
  if (!tree || !operations.length) return tree;
  let root = tree;
  for (const op of operations) {
    let target = null;
    let parent = null;
    const currentSources = new Map();
    const selected = new Set(op.roots.flatMap((node) => [node.id, node.sourceId].filter(Boolean)));
    function find(node, ancestor = null) {
      if (node.id === op.targetId || node.sourceId === op.targetId) { target = node; parent = ancestor; }
      if (selected.has(node.id) || selected.has(node.sourceId)) currentSources.set(node.id, node);
      (node.children || []).forEach((child) => find(child, node));
    }
    find(root);
    const container = op.placement === "inside" ? target : parent;
    if (!container && !op.hideSourcesIfTargetHidden) continue;
    let serial = 0;
    function pending(node) {
      // An in-tree move keeps the server identity. Subsequent moves/edits can
      // queue against it and resolve fresh versions when their turn arrives.
      if (op.mode === "move" && op.preserveIdentity) return { ...node,
        pendingTreeMove: true, children: (node.children || []).map(pending) };
      const source = op.mode === "copy" && op.copyBehavior !== "reference" ? independentCopyPreview(node) : node;
      const item = { ...source, optimisticPending: true, canMoveNode: false, canManage: false,
        canCreateNode: false, canAcceptDrop: false, timelineMoveEnabled: false,
        canEdit: false, canEditTask: false, availableProcessActions: [], canMoveDepartment: false };
      // Pending clones have no actionable server identity. Moves also use
      // preview IDs so a queued child edit cannot target an ambiguous branch.
      item.id = `pending-tree:${op.id}:${serial++}`;
      item.sourceId = item.id;
      item.quickCreatePending = true;
      item.quickCreateError = op.error || "";
      item.children = (node.children || []).map(pending);
      return item;
    }
    const nodes = op.roots.map(node => pending(op.mode === "move" && op.preserveIdentity
      ? currentSources.get(node.id) || node : node));
    function update(node) {
      const previous = node.children || [];
      let children = previous.filter(child => op.mode !== "move"
        || (!selected.has(child.id) && !selected.has(child.sourceId))).map(update);
      if (node === container) {
        const index = op.placement === "inside" ? children.length
          : children.findIndex(child => child.id === target.id) + (op.placement === "after" ? 1 : 0);
        children.splice(Math.max(0, index), 0, ...nodes);
      }
      // Preserve unrelated branches, their node props and measurement caches.
      return children.length === previous.length && children.every((child, i) => child === previous[i])
        ? node : { ...node, children };
    }
    root = update(root);
  }
  return root;
}
