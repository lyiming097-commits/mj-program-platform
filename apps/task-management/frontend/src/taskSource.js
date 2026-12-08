import { isOriginalTimelineTask } from "./taskReferenceIdentity.js";

// Source describes creation provenance, never a task's current tree position.
export const taskSourceResolverKey = Symbol("taskSourceResolver");
export const taskSourceNavigationKey = Symbol("taskSourceNavigation");

const sourceLabelSegmenter = typeof Intl.Segmenter === "function"
  ? new Intl.Segmenter("zh-CN", { granularity: "grapheme" }) : null;

// Shorten presentation only; navigation and the accessible name retain the source.
export function taskSourceDisplayLabel(label) {
  const text = String(label || "");
  const characters = sourceLabelSegmenter
    ? Array.from(sourceLabelSegmenter.segment(text), item => item.segment) : Array.from(text);
  return characters.length > 8 ? `${characters.slice(0, 8).join("")}...` : text;
}

// Originals, references and summary cards expose the same creation provenance.
export function taskNodeSourceLabel(node, resolve) {
  if (!node || node.quickCreate || node.isTask === false
    || (node.kind && node.kind !== "task")) return "";
  return resolve(node);
}

export function taskSourceTaskId(node) {
  if (!node || node.detailsRedacted || node.canViewDetails === false) return "";
  const task = node.task || node;
  if (task.detailsRedacted || task.canViewDetails === false || node.quickCreate) return "";
  return String(node.manualArchive ? node.archiveRecord?.taskId || "" : task.taskId || task.id || "");
}

// Only call with freshly authorized task data. A displayed source name or a
// reference's placement is not evidence of access to its creation view.
export function taskSourceDestination(task, views = []) {
  if (task.originalPosition) {
    const position = task.originalPosition;
    return taskSourceDestination({ ...task, originalPosition: null,
      sourceScope: position.scope, sourceDepartmentId: position.departmentId,
      sourceUserId: position.ownerUserId, sourceViewId: position.viewId,
      sourceViewKey: position.kind === "memo" ? "memo" : "" }, views);
  }
  const scope = task.sourceScope || task.originScope;
  if (scope === "company") return { targetView: "company", targetProjectionKey: "company", treeScope: "company" };
  if (scope === "department") {
    const treeDepartmentId = String(task.sourceDepartmentId || task.originDepartmentId || "");
    if (!treeDepartmentId) throw new Error("该任务缺少来源部门信息");
    return { targetView: "department", targetProjectionKey: "department", treeScope: "department", treeDepartmentId };
  }
  const viewId = String(task.sourceViewId || "");
  const view = views.find(item => String(item.viewId) === viewId);
  const key = task.sourceViewKey || view?.key;
  if (viewId && !["personal", "todo_timeline", "memo"].includes(key)) {
    if (!view) throw new Error("来源视图已删除或当前账号无权打开");
    return { targetView: view.id, targetProjectionKey: `custom:${viewId}:${view.ownerUserId}`,
      treeScope: "person", treeUserId: String(view.ownerUserId), treeViewId: viewId };
  }
  const treeUserId = String(task.sourceUserId || task.personalWorkOwnerId || task.createdBy || task.createdByUserId || task.originUserId || "");
  if (!treeUserId) throw new Error("该任务缺少来源视图信息");
  return { targetView: "personal", targetProjectionKey: `personal:${treeUserId}`, treeScope: "person", treeUserId };
}

// Find an existing original, never fabricate a date from start/due dates.
export function personalTaskSourcePosition(workspace, task, today) {
  const taskId = String(task.id);
  const latest = new Map();
  for (const version of workspace.todoTimelineVersions || []) {
    const previous = latest.get(version.effectiveDate);
    if (!previous || Number(version.version) >= Number(previous.version)) latest.set(version.effectiveDate, version);
  }
  const collection = [...(workspace.personalCollectionVersions || [])]
    .filter(row => row.effectiveDate <= today)
    .sort((a, b) => String(b.effectiveDate).localeCompare(String(a.effectiveDate)) || Number(b.version) - Number(a.version))[0];
  const positions = [];
  for (const state of [...latest.values(), ...(collection ? [{ ...collection, sourceCollection: true }] : [])]) {
    const date = state.sourceCollection ? today : state.effectiveDate;
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || date === "0001-01-01") continue;
    const categories = new Map((state.categories || []).map(row => [String(row.id), row]));
    const add = (row, categoryId) => {
      const original = typeof row.isOriginal === "boolean" ? row.isOriginal
        : !state.dailyArrangement && isOriginalTimelineTask(task,
          workspace.treeUserId || task.sourceUserId || task.personalWorkOwnerId,
          row.contentTaskId ? row.id : "");
      if (row.hidden || !original) return;
      let category = categories.get(String(categoryId || "")), memo = false;
      const seen = new Set();
      while (category && !seen.has(category.id)) {
        seen.add(category.id);
        if (category.defaultRole === "memo") memo = true;
        category = categories.get(String(category.parentId || ""));
      }
      positions.push({ timeline: true, timelineDate: date, timelineMonthKey: date.slice(0, 7),
        fullTree: Boolean(state.sourceCollection), master: Boolean(state.sourceCollection && !memo), memo,
        timelineNodeId: row.contentTaskId ? String(row.id) : "" });
    };
    for (const row of state.categories || []) {
      if (String(row.contentTaskId) === taskId && row.displayType === "task") add(row, row.parentId);
    }
    for (const row of state.taskPlacements || []) {
      if (String(row.taskId) === taskId) add(row, row.categoryId);
    }
  }
  return positions.sort((a, b) => Number(b.timelineDate === today) - Number(a.timelineDate === today)
    || b.timelineDate.localeCompare(a.timelineDate) || Number(b.fullTree) - Number(a.fullTree))[0] || null;
}

export function formatTaskSource(source, ownerUserId) {
  if (!source?.key) return "来源未知";
  if (source.key === "view:personal" || source.key === `person:${ownerUserId}`) return "工作计划";
  if (!source.name) return "来源未知";
  return source.key.startsWith("view:") ? `我的-${source.name}` : source.name;
}

export function createTaskSourceResolver({ departments = [], views = [], userId = "" } = {}) {
  const departmentNames = new Map(departments.map(department => [String(department.id), department.name]));
  const sourceViews = new Map(views.map(view => [String(view.viewId || view.id), view]));
  return node => {
    const task = node?.task || node;
    if (!task || node.detailsRedacted || node.canViewDetails === false
      || task.detailsRedacted || task.canViewDetails === false) return "";
    if (task.source?.key) return formatTaskSource(task.source, userId);
    const scope = task.sourceScope || task.originScope;
    if (scope === "company") return "公司任务";
    if (scope === "department") {
      const departmentId = String(task.sourceDepartmentId || task.originDepartmentId || "");
      const originName = !task.sourceDepartmentId || departmentId === String(task.originDepartmentId)
        ? task.originDepartmentName : "";
      return departmentNames.get(departmentId) || task.sourceDepartmentName || originName || "部门任务";
    }
    const view = sourceViews.get(String(task.sourceViewId));
    const viewKey = task.sourceViewKey || view?.key;
    if (task.sourceViewId && !["personal", "todo_timeline", "memo"].includes(viewKey)) {
      return view?.name ? `我的-${view.name}` : "自定义视图";
    }
    const creatorId = String(task.createdBy || task.createdByUserId || task.originUserId || "");
    if (creatorId && creatorId === String(userId)) return "工作计划";
    return task.createdByName || task.creatorName || task.originUserName || creatorId || "来源未知";
  };
}
