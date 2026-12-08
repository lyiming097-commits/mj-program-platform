// Build the shared relationships once per projection, not once per date. The
// caller owns this selector; it must be rebuilt when tasks or structure change.
export function createDailyStructureSelector(state, sources) {
  const sourceIds = new Set(sources.map((row) => row.id));
  const tasksById = new Map(sources.map((row) => [row.id, row.task]));
  const parents = new Map();
  const content = new Map();
  const primaryTaskIds = new Set();
  const labelRows = [];
  // The unified collection is a manually arranged graph. Merely receiving or
  // creating an external task must not synthesize a position in that graph.
  const explicitPositionsOnly = state.dailyArrangement
    || (state.sharedTree && state.categories.some((row) => row.defaultRole === "memo"));
  for (const row of state.categories) {
    if (row.contentTaskId && !sourceIds.has(row.contentTaskId)) continue;
    const ref = `c:${row.id}`;
    parents.set(ref, row.parentId ? `c:${row.parentId}` : row.parentTaskId ? `t:${row.parentTaskId}` : "day");
    const task = tasksById.get(row.contentTaskId);
    if (row.isOriginal === true || (row.isOriginal !== false && row.id === String(task?.originalTodoCategoryId || ""))) {
      primaryTaskIds.add(row.contentTaskId);
    }
    if (row.contentTaskId && row.displayType === "task") {
      content.set(ref, row.contentTaskId);
    } else labelRows.push([ref, row]);
  }
  for (const id of sourceIds) {
    const placement = state.placements.get(id);
    if (explicitPositionsOnly && !placement) continue;
    if (placement?.hidden) continue;
    const parent = placement?.parentTaskId ? `t:${placement.parentTaskId}`
      : placement?.categoryId ? `c:${placement.categoryId}` : "day";
    parents.set(`t:${id}`, parent);
    content.set(`t:${id}`, id);
  }
  const children = new Map();
  for (const [ref, parent] of parents) {
    if (!children.has(parent)) children.set(parent, []);
    children.get(parent).push(ref);
  }
  // The fixed memo is a collection-only branch. Exclude its occurrences,
  // not task identities: a reference placed outside it may still match a date.
  const memoNodes = new Set();
  const memoPending = state.categories.filter((row) => row.defaultRole === "memo").map((row) => `c:${row.id}`);
  while (memoPending.length) {
    const ref = memoPending.pop();
    if (memoNodes.has(ref)) continue;
    memoNodes.add(ref);
    memoPending.push(...children.get(ref) || []);
  }
  const memoTaskIds = new Set([...memoNodes].map((ref) => content.get(ref)).filter(Boolean));
  const contentRows = [...content];
  const retainedSeeds = state.categories.filter((row) => !state.sharedTree && row.keepSubtree === true && parents.has(`c:${row.id}`))
    .map((row) => `c:${row.id}`);
  // Start with active tasks and their descendants, then add only ancestor
  // paths. Ancestors brought in for context never activate sibling branches.
  return (intrinsicIds, { fullTree = false, day = "" } = {}) => {
    const included = (ref) => fullTree || !memoNodes.has(ref);
    const labels = labelRows.filter(([ref, row]) => included(ref) && (fullTree || state.dailyArrangement || (day && row.startDate === day)
      || (!state.sharedTree && (row.keepVisible === true || (row.keepVisible !== false && !row.rolledFromDate)))))
      .map(([ref]) => ref);
    const seeds = contentRows.filter(([ref, id]) => included(ref) && intrinsicIds.has(id)).map(([ref]) => ref);
    seeds.push(...retainedSeeds.filter(included));
    const nodes = new Set();
    const pending = [...seeds];
    while (pending.length) {
      const ref = pending.pop();
      if (nodes.has(ref) || !included(ref)) continue;
      nodes.add(ref);
      pending.push(...children.get(ref) || []);
    }
    const ancestors = new Set();
    for (const ref of [...seeds, ...labels]) {
      let current = ref;
      while (parents.has(current) && !ancestors.has(current) && included(current)) {
        ancestors.add(current);
        nodes.add(current);
        current = parents.get(current);
      }
    }
    const excludedTaskIds = fullTree ? new Set() : new Set(memoTaskIds);
    if (explicitPositionsOnly) {
      const placedIds = new Set(content.values());
      for (const id of sourceIds) if (!placedIds.has(id)) excludedTaskIds.add(id);
    }
    return { nodes, primaryTaskIds, excludedTaskIds,
      taskIds: new Set([...nodes].map((ref) => content.get(ref)).filter(Boolean)) };
  };
}

export function dailyStructureSelection(state, sources, intrinsicIds, options = {}) {
  return createDailyStructureSelector(state, sources)(intrinsicIds, options);
}
