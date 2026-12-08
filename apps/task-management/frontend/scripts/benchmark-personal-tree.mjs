// Synthetic CPU benchmark; no browser, API, credentials or business writes.
// Override TASK_BENCH_PROJECTION with a frozen module path to compare versions.
import { performance } from "node:perf_hooks";
import { createHash } from "node:crypto";

const { buildTaskTodoTimelineProjection } = await import(process.env.TASK_BENCH_PROJECTION
  || new URL("../src/taskTodoTimelineProjection.js", import.meta.url).href);
const today = "2026-11-05";
const tasks = Array.from({ length: 500 }, (_, i) => ({
  id: String(i + 1), content: `任务${i + 1}`, isTask: true, createdByUserId: "me",
  assigneeUserId: i % 5 === 0 ? "other" : "me", personalWorkOwnerId: "me",
  createdAt: "2026-11-01T02:00:00Z", workflowState: i % 7 === 0 ? "completed" : "processing",
  startDate: `2026-11-${String(i % 28 + 1).padStart(2, "0")}`,
  estimatedCompletionDate: "", timelineEndDate: i % 7 === 0 ? "2026-11-04" : "",
}));
const version = {
  effectiveDate: "0001-01-01", sharedTree: true, version: 1,
  categories: Array.from({ length: 100 }, (_, i) => ({
    id: `label-${i}`, name: `标签${i}`,
    parentId: i % 5 === 0 ? "" : `label-${i - i % 5}`,
  })),
  taskPlacements: tasks.map((task, i) => ({ taskId: task.id, categoryId: `label-${i % 100}`, sortOrder: i })),
  taskCategories: [],
};

for (const [name, extra] of [
  ["canvas", { activeMonth: "2026-11" }],
  ["calendar", { calendarRange: { start: "2026-10-26", end: "2026-12-06" } }],
  ["collection", { activeMonth: "2026-11", fullTree: true, fullTreeDate: today, collectionMode: "master" }],
]) {
  const times = [];
  let value;
  for (let i = 0; i < 5; i++) {
    const start = performance.now();
    value = buildTaskTodoTimelineProjection(tasks, today, {
      versions: [version], masterTree: true, currentUserId: "me", ...extra,
    });
    times.push(performance.now() - start);
  }
  console.log(JSON.stringify({
    name, medianMs: times.sort((a, b) => a - b)[2],
    sha256: createHash("sha256").update(JSON.stringify(value)).digest("hex"),
    instances: value.taskInstances.length,
  }));
}
