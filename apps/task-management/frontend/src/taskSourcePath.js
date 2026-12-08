import { taskSourceTaskId } from "./taskSource.js";

export const taskSourcePathKey = Symbol("taskSourcePath");
const unavailable = "暂无可查看的来源路径";

// Documents and task summaries must already be filtered by the server's permissions.
export function taskMapSourcePath(map, taskId, tasks = []) {
  const rows = new Map((map?.document?.nodes || []).map(row => [row.id, row]));
  let row = [...rows.values()].find(item => item.type === "task" && String(item.taskId) === String(taskId));
  if (!row) return [];
  const summaries = new Map((map.tasks || []).map(task => [String(task.id), task]));
  for (const task of tasks) {
    const previous = summaries.get(String(task.id));
    if (!previous || Number(task.version) >= Number(previous.version)) summaries.set(String(task.id), task);
  }
  const labels = [], visited = new Set();
  while (row && !visited.has(row.id)) {
    visited.add(row.id);
    const task = summaries.get(String(row.taskId));
    const protectedTask = map.nodeCapabilities?.[row.id]?.detailsRedacted
      || !task || task.detailsRedacted || task.canViewDetails === false;
    labels.unshift({ type: row.type === "text" ? "text" : "task", text: String(row.type === "text" ? row.text || "空白文本"
      : protectedTask ? "无权查看的任务" : task.content || task.title || "未命名任务").replace(/\s+/g, " ").trim() });
    if (row.id === map.document.rootId) {
      if (map.kind === "daily" && map.effectiveDate) labels[0].text += ` · ${map.effectiveDate}`;
      return labels;
    }
    row = rows.get(row.parentId);
  }
  return [];
}

export function createTaskSourcePathLoader({ workspace, contextKey, getTask, getMap }) {
  const pending = new Map();
  return async node => {
    const taskId = taskSourceTaskId(node);
    if (!taskId) throw new Error(unavailable);
    const context = contextKey();
    const local = workspace();
    for (const map of local.taskMapDocuments || []) {
      const path = taskMapSourcePath(map, taskId, local.tasks);
      if (path.length) return path;
    }
    const key = `${context}:${taskId}`;
    if (pending.has(key)) return pending.get(key);
    const current = () => {
      if (context !== contextKey()) throw new Error("视图已变化，请重新查看来源路径");
    };
    const request = (async () => {
      const response = await getTask(taskId);
      current();
      const task = response.item || response.task;
      if (String(task?.id) !== taskId || task.isTask === false || task.detailsRedacted
        || task.canViewDetails === false || !task.originalPosition?.documentId) throw new Error(unavailable);
      const result = await getMap(task.originalPosition.documentId);
      current();
      const map = result.item;
      if (String(map?.id) !== String(task.originalPosition.documentId)) throw new Error(unavailable);
      const path = taskMapSourcePath(map, taskId);
      if (!path.length) throw new Error(unavailable);
      return path;
    })();
    pending.set(key, request);
    try { return await request; }
    finally { if (pending.get(key) === request) pending.delete(key); }
  };
}
