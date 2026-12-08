// Archive entries show immutable snapshots without becoming work-plan positions.
export const ARCHIVE_ROOT_ID = "todo-timeline:archived";
export const ARCHIVE_PENDING_ID = "00000000-0000-4000-8000-000000000001";
export const ARCHIVE_TRASH_ID = "00000000-0000-4000-8000-000000000002";
const systemLabels = () => [
  { id: ARCHIVE_PENDING_ID, parentId: null, title: "待归档", sortOrder: -2, systemRole: "pending" },
  { id: ARCHIVE_TRASH_ID, parentId: null, title: "回收站", sortOrder: -1, systemRole: "trash" },
];
export const archiveLabels = labels => [...systemLabels(), ...(labels || []).filter(row => ![ARCHIVE_PENDING_ID, ARCHIVE_TRASH_ID].includes(row.id))];
export const archiveLabelNodeId = id => `archive-label:${id}`;
export const archiveRecordNodeId = id => `archive-record:${id}`;
export function archiveCompletionDate(task = {}) {
  // endedAt is an instant; archive groups use the same Shanghai business date
  // as the task service. Never substitute capture/deletion time for completion.
  if (task.endedAt) {
    const stamp = new Date(task.endedAt);
    if (Number.isFinite(stamp.valueOf())) return new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
    }).format(stamp);
  }
  const day = task.timelineEndDate;
  if (typeof day === "string" && /^\d{4}-\d{2}-\d{2}$/.test(day)
    && Number.isFinite(Date.parse(`${day}T00:00:00Z`))
    && new Date(`${day}T00:00:00Z`).toISOString().slice(0, 10) === day) return day;
  return "";
}
export const archiveUnavailableTitle = status => ({ deleted: "原任务已删除",
  "not-task": "原任务已转为标签", unavailable: "暂无权限查看归档",
  "legacy-unfrozen": "历史归档尚未保存快照" }[status] || "归档暂不可用");

export function archiveLabelOptions(labels = []) {
  const children = new Map();
  labels.forEach(label => {
    const parent = String(label.parentId || "");
    if (!children.has(parent)) children.set(parent, []);
    children.get(parent).push(label);
  });
  const result = [], visited = new Set();
  const walk = (parent, path) => {
    for (const label of (children.get(parent) || []).sort((a, b) => a.sortOrder - b.sortOrder)) {
      if (visited.has(label.id)) continue;
      visited.add(label.id);
      const titles = [...path, label.title];
      result.push({ ...label, path: titles.join(" / "), depth: path.length });
      walk(String(label.id), titles);
    }
  };
  walk("", []);
  return result;
}

export function buildManualArchiveTree(archive = {}, { readOnly = false } = {}) {
  const fixed = { virtual: true, manualArchive: true, timelineProjection: true,
    canMove: false, canMoveNode: false, canAcceptDrop: false, canCreateTask: false,
    canEditTask: false, canProcessTask: false, canDeleteTask: false, canRemoveNode: false,
    canEdit: false, availableProcessActions: [], isReference: false, isOriginal: false };
  const root = { ...fixed, id: ARCHIVE_ROOT_ID, sourceId: ARCHIVE_ROOT_ID, kind: "map",
    title: "任务归档", fixedRoot: true, minimalRoot: true, timelineType: "archived",
    timelinePersonalTaskRoot: true, canCreateCategory: !readOnly, children: [],
    archiveReadOnly: readOnly, canAcceptDrop: !readOnly,
    summaryCount: 0, meta: "" };
  const labels = new Map();
  const labelOptions = archiveLabelOptions(archiveLabels(archive.labels));
  const labelPaths = new Map(labelOptions.map(row => [row.id, row.path]));
  for (const label of labelOptions) {
    const id = archiveLabelNodeId(label.id);
    const trashed = label.systemRole === "trash" || labels.get(String(label.parentId))?.archiveTrashed === true;
    const editable = !readOnly && !label.systemRole && !trashed;
    const node = { ...fixed, id, sourceId: id, nodeId: id, entityId: label.id,
      archiveLabelId: label.id, archiveParentId: label.parentId || "", kind: "category",
      title: label.title, timelineType: "archive-label", canManage: editable,
      archiveSystemRole: label.systemRole || "", archiveTrashed: trashed, archiveReadOnly: readOnly,
      canMove: !readOnly && !label.systemRole, canMoveNode: !readOnly && !label.systemRole,
      timelineMoveEnabled: !readOnly && !label.systemRole,
      canAcceptDrop: !readOnly, canInlineRename: editable, canCreateCategory: editable,
      archiveSortOrder: label.sortOrder || 0, children: [] };
    labels.set(String(label.id), node);
    (labels.get(String(label.parentId)) || root).children.push(node);
  }
  for (const record of archive.records || []) {
    const parent = labels.get(String(record.labelId));
    if (!parent) continue;
    const id = archiveRecordNodeId(record.id);
    const available = record.status === "available" && Boolean(record.task);
    const task = available ? record.task : {};
    const completedOn = archiveCompletionDate(task);
    const classification = labelPaths.get(record.labelId) || "";
    parent.children.push({ ...task, ...fixed, id, sourceId: id, nodeId: id,
      entityId: record.id, taskId: String(record.taskId || ""), archiveRecordId: record.id,
      archiveRecord: record, archiveUnavailable: !available, kind: available ? "task" : "category",
      title: available ? task.content || task.title : archiveUnavailableTitle(record.status),
      archiveSearchText: available ? `${classification} ${completedOn} ${completedOn.slice(0, 7)}` : "",
      owner: task.assignees?.[0]?.userName || "待分配",
      person: task.assignees?.[0]?.userName || "", ownerType: "employee",
      isReference: true, archiveSnapshot: true, canViewDetails: available || record.status === "legacy-unfrozen", canInlineRename: false,
      canMove: !readOnly, canMoveNode: !readOnly, archiveReadOnly: readOnly,
      timelineMoveEnabled: !readOnly,
      archiveParentId: record.labelId, archiveTrashed: parent.archiveTrashed,
      archiveSortOrder: record.sortOrder ?? Number.MAX_SAFE_INTEGER,
      timelineType: "archive-record", personalWorkReadOnly: readOnly, children: [] });
  }
  const count = node => {
    if (node.archiveRecordId) return 1;
    node.children.sort((a, b) => a.archiveSortOrder - b.archiveSortOrder);
    node.summaryCount = node.children.reduce((total, child) => total + count(child), 0);
    node.meta = `${node.summaryCount}项`;
    return node.summaryCount;
  };
  count(root);
  root.summaryCount -= labels.get(ARCHIVE_TRASH_ID).summaryCount;
  root.meta = `${root.summaryCount}项`;
  // Group only the records within each saved trash category. Categories stay
  // intact and keep their real IDs/parents, so restoring a whole branch is
  // independent of its tasks' completion months.
  const groupTrash = node => {
    for (const child of node.children) if (!child.archiveRecordId) groupTrash(child);
    if (!node.archiveTrashed) return;
    const months = new Map();
    for (const child of node.children.filter(row => row.archiveRecordId)) {
      const month = child.archiveUnavailable ? "" : archiveCompletionDate(child.archiveRecord.task || {}).slice(0, 7);
      if (!months.has(month)) months.set(month, []);
      months.get(month).push(child);
    }
    node.children = [...node.children.filter(row => !row.archiveRecordId),
      ...[...months].sort(([a], [b]) => b.localeCompare(a)).map(([month, records]) => {
        const id = `archive-month:${node.archiveLabelId}:${month || 'unknown'}`;
        return { ...fixed, id, sourceId: id, kind: "category", archiveMonthGroup: true,
          archiveSystemRole: "month", archiveTrashed: true, archiveReadOnly: readOnly,
          title: month ? `${month.slice(0, 4)}年${Number(month.slice(5))}月` : "日期未记录",
          summaryCount: records.length, meta: `${records.length}项`, children: records };
      })];
  };
  groupTrash(labels.get(ARCHIVE_TRASH_ID));
  return root;
}

export function archiveDrop(sources, target, placement = "inside", parentOf = () => null) {
  if (!target?.manualArchive && !sources.some(node => node?.manualArchive)) return null;
  const invalid = error => ({ error });
  if (!target?.manualArchive || !sources.length || sources.some(node => !node?.manualArchive)) return invalid("归档记录只能在任务归档内整理");
  if (target.archiveReadOnly || sources.some(node => node.archiveReadOnly || node.canMoveNode !== true)) return invalid("固定分类或只读归档不能移动");
  if (placement !== "inside" && (target.archiveSystemRole || target.fixedRoot)) return invalid("固定分类不能参与排序");
  const parent = placement === "inside" ? target : parentOf(target.id);
  if (target.archiveMonthGroup || parent?.archiveMonthGroup) return invalid("年月仅用于查看，请拖到归档分类整理");
  if (!parent || parent.archiveRecordId) return invalid("请放入归档分类");
  if (parent.fixedRoot && sources.some(node => node.archiveRecordId)) return invalid("归档记录必须放在归档分类下");
  if (parent.archiveSystemRole === "pending" && sources.some(node => node.archiveLabelId)) return invalid("待归档只收录任务记录");
  const ids = new Set(sources.map(node => node.id));
  let current = parent;
  while (current) {
    if (ids.has(current.id)) return invalid("不能移动到自己或自己的下级");
    current = parentOf(current.id);
  }
  if (ids.has(target.id)) return invalid("不能移动到自身");
  return { action: "move-entries", placement,
    entries: sources.map(node => ({ kind: node.archiveRecordId ? "record" : "label", id: node.archiveRecordId || node.archiveLabelId })),
    target: { kind: target.fixedRoot ? "root" : target.archiveRecordId ? "record" : "label",
      id: target.archiveRecordId || target.archiveLabelId || "" } };
}

// Apply position-only previews to a cloned document. Snapshots stay unchanged.
export function previewArchiveChange(document, change) {
  const labels = new Map(archiveLabels(document.labels).map(row => [row.id, row]));
  const rows = kind => kind === "label" ? document.labels : document.records;
  const key = kind => kind === "label" ? "parentId" : "labelId";
  const trashed = id => {
    const seen = new Set();
    while (id && !seen.has(id)) {
      if (id === ARCHIVE_TRASH_ID) return true;
      seen.add(id); id = labels.get(id)?.parentId;
    }
    return false;
  };
  const move = (row, kind, parent) => {
    if (trashed(parent) && !trashed(row[key(kind)])) row.trashedFrom = row[key(kind)];
    if (!trashed(parent)) delete row.trashedFrom;
    row[key(kind)] = parent;
  };
  if (change.action === "move-entries") {
    const target = change.target.kind === "root" ? null : change.target.kind === "label" ? labels.get(change.target.id)
      : document.records.find(row => row.id === change.target.id);
    const parent = change.placement === "inside" ? target?.id || null : target?.[key(change.target.kind)] || null;
    const selected = (change.entries || []).filter(entry => {
      let ancestor = rows(entry.kind).find(row => row.id === entry.id)?.[key(entry.kind)];
      const seen = new Set();
      while (ancestor && !seen.has(ancestor)) {
        if (change.entries.some(other => other.kind === "label" && other.id === ancestor)) return false;
        seen.add(ancestor); ancestor = labels.get(ancestor)?.parentId;
      }
      return true;
    });
    const moved = [];
    for (const entry of selected) {
      const row = rows(entry.kind).find(row => row.id === entry.id);
      if (row) { move(row, entry.kind, parent); moved.push(row); }
    }
    const siblings = [...document.labels.filter(row => row.parentId === parent), ...document.records.filter(row => row.labelId === parent)]
      .filter(row => !moved.includes(row)).sort((a, b) => (a.sortOrder || 0) - (b.sortOrder || 0));
    let index = change.placement === "inside" ? siblings.length : siblings.indexOf(target) + (change.placement === "after" ? 1 : 0);
    siblings.splice(Math.max(0, index), 0, ...moved);
    siblings.forEach((row, index) => { row.sortOrder = index; });
  } else if (/^(delete|remove|restore|purge)-(label|record)$/.test(change.action)) {
    const kind = change.labelId ? "label" : "record";
    const row = rows(kind).find(row => row.id === (change.labelId || change.recordId));
    if (!row) return;
    if (change.action.startsWith("purge")) {
      const removed = new Set(kind === "label" ? [row.id] : []);
      for (let i = 0; i < document.labels.length; i++) for (const label of document.labels) if (removed.has(label.parentId)) removed.add(label.id);
      document.labels = document.labels.filter(row => !removed.has(row.id));
      document.records = document.records.filter(record => !removed.has(record.labelId) && !(kind === "record" && record.id === row.id));
    } else {
      const original = row.trashedFrom;
      const parent = change.action.startsWith("restore")
        ? original && labels.has(original) && !trashed(original) ? original : kind === "label" ? null : ARCHIVE_PENDING_ID
        : ARCHIVE_TRASH_ID;
      move(row, kind, parent);
    }
  }
}
