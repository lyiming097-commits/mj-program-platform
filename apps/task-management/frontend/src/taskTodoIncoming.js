export function taskBelongsToPersonalWork(task, userId) {
  if (!userId || task.isTask === false || task.isDeleted || task.detailsRedacted || task.isProjectionContext
    || (task.sourceViewKey === "memo" && !task.originalTodoCategoryId)) return false;
  const ownerId = String(userId);
  if (String(task.createdBy ?? task.createdByUserId ?? task.created_by_user_id ?? "") === ownerId) return true;
  const assignees = Array.isArray(task.assignees) ? task.assignees : [];
  if (assignees.length) return assignees.some((person) => String(person.userId || person.id || "") === ownerId);
  return String(task.assigneeUserId || "") === ownerId;
}

// Queue membership is checked by the server. Creation provenance decides
// local/incoming; origin fields only name the external source group.
export function taskIncomingSource(task, userId) {
  const senderId = String(task.originUserId || task.createdByUserId || "");
  if (!userId || String(task.personalWorkOwnerId || "") === String(userId)) return null;
  if (task.originScope === "department" && task.originDepartmentId) {
    return { key: `department:${task.originDepartmentId}`, name: task.originDepartmentName || "部门", type: "department" };
  }
  if (task.originScope === "company") return { key: "company", name: "公司", type: "company" };
  if (!senderId) return { key: "external", name: "外部任务", type: "person" };
  return { key: `person:${senderId}`, name: task.originUserName || task.createdByName || senderId, type: "person" };
}

export function groupTimelineIncoming(roots, other, entries, retainedInstances, rootEntries, userId) {
  // Older user-created labels under Other remain editable in the daily log.
  // Automatic source groups only contain shared task entries; they are not
  // user labels and never acquire their own persistent hierarchy or ACL.
  roots.push(...other.children);
  other.children = [];
  rootEntries.push(...other.entries.filter((entry) => !taskIncomingSource(entry.task, userId)
    || entry.inDay || entry.entries.length || entry.categories.length));
  const placed = new Set();
  const visit = (node) => {
    if (node.task) placed.add(node.id);
    if (node.taskEntry) placed.add(node.taskEntry.id);
    [...(node.children || node.categories || []), ...(node.entries || [])].forEach(visit);
  };
  roots.filter((category) => category !== other).forEach(visit);
  rootEntries.forEach(visit);
  const groups = new Map();
  for (const entry of entries) {
    if (entry.incomingEligible === false) continue;
    const source = taskIncomingSource(entry.task, userId);
    if (!source) continue;
    if (!groups.has(source.key)) groups.set(source.key, {
      id: `source:${source.key}`, name: source.name, incomingGroup: true, sourceType: source.type,
      children: [], entries: [], tasks: [], taskCount: 0,
    });
    const group = groups.get(source.key);
    const reference = { ...entry, entries: [], categories: [], incomingEntry: true,
      ...(placed.has(entry.id) ? { instanceId: `${entry.id}:other:${entry.id}`, otherProjectionRootId: entry.id } : {}),
    };
    // Replace the unplaced primary entry in the instance lookup, or append an
    // independent visual reference when the task already has a log position.
    if (placed.has(entry.id)) retainedInstances.push(reference);
    else Object.assign(entry, reference);
    group.entries.push(reference);
    group.tasks.push(entry.task);
    group.taskCount += 1;
  }
  other.name = "他人交办我的";
  other.incomingRoot = true;
  other.entries = [];
  other.tasks = [];
  const rank = { company: 0, department: 1, person: 2 };
  other.children = [...groups.values()].sort((a, b) => rank[a.sourceType] - rank[b.sourceType]
    || a.name.localeCompare(b.name, "zh-CN") || a.id.localeCompare(b.id));
  other.children.forEach((group, index) => { group.sortOrder = index; });
  other.sortOrder = Number.MAX_SAFE_INTEGER;
  return roots;
}
