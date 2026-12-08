import { buildTaskTodoTimelineProjection } from "./taskTodoTimelineProjection.js";
import { normalizeMindMapSearchText, taskMindMapSearchText } from "./taskMindMapSearch.js";

// Retain only text and stable paths. The workspace owns this index, so changing
// data, identity or day discards it; typing and switching months reuse it.
export function buildTodoTimelineSearchIndex(tasks, today, options) {
  const taskText = new Map(tasks.map((task) => [String(task.id), taskMindMapSearchText(task)]));
  const projection = buildTaskTodoTimelineProjection(tasks, today,
    { ...options, activeMonth: undefined });
  const results = [];
  for (const year of projection.years) for (const month of year.months) for (const week of month.weeks) {
    for (const day of week.days) {
      if (!day.inMonth) continue;
      const ancestors = ["todo-timeline:root", "todo-timeline:month-picker",
        `todo-timeline:week:${month.key}:${week.key}`, `todo-timeline:day:${month.key}:${day.date}`];
      const visit = (row, path) => {
        const entry = row.task ? row : row.taskEntry;
        const id = entry ? `task:todo-timeline:${month.key}:${day.date}:${entry.instanceId || entry.id}`
          : `todo-timeline:category:${month.key}:${day.date}:${row.instanceId || row.id || "uncategorized"}`;
        const title = entry ? entry.task.content : row.name;
        results.push({ result: { nodeId: id, ancestorIds: path, title, kind: entry ? "task" : "category" },
          text: entry ? taskText.get(entry.id) || "" : normalizeMindMapSearchText(title) });
        for (const child of [...(row.children || row.categories || []), ...(row.entries || [])]) visit(child, [...path, id]);
      };
      for (const row of [...day.categories, ...day.rootEntries]) visit(row, ancestors);
    }
  }
  return results;
}

export function searchTodoTimelineIndex(index, tokens) {
  if (!tokens.length) return [];
  return index.filter((row) => tokens.every((token) => row.text.includes(token))).map((row) => row.result);
}

export function searchTodoTimeline(tasks, today, options, tokens) {
  if (!tokens.length) return [];
  return searchTodoTimelineIndex(buildTodoTimelineSearchIndex(tasks, today, options), tokens);
}
