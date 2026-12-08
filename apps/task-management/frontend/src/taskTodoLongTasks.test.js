import test from "node:test";
import assert from "node:assert/strict";
import { personalLongTaskGroups } from "./taskTodoLongTasks.js";

const task = (id, extra = {}) => ({ id, content: `任务${id}`, isTask: true,
  planningHorizon: "long", workflowState: "processing", canViewDetails: true, ...extra });

test("long work has one read-only index entry per visible unfinished task", () => {
  const groups = personalLongTaskGroups([
    task("1", { estimatedCompletionDate: "2026-10-30" }),
    task("1", { estimatedCompletionDate: "2026-10-30" }),
    task("2", { estimatedCompletionDate: "2026-11-10" }),
    task("3", { estimatedCompletionDate: null }),
    task("4", { planningHorizon: "short" }),
    task("5", { workflowState: "completed" }),
    task("6", { workflowState: "terminated" }),
    task("7", { canViewDetails: false }),
    task("8", { detailsRedacted: true }),
  ], "2026-11-01");
  assert.deepEqual(groups.map((group) => [group.key, group.tasks.map((entry) => entry.task.id)]), [
    ["overdue", ["1"]], ["other", ["2", "3"]],
  ]);
});

test("long work preserves authorized parent and label path as display context", () => {
  const groups = personalLongTaskGroups([
    task("parent", { planningHorizon: "short" }),
    task("child", { estimatedCompletionDate: "2026-11-10" }),
  ], "2026-11-01", {
    categories: [{ id: "label", name: "项目" }],
    taskPlacements: [{ taskId: "parent", categoryId: "label" },
      { taskId: "child", parentTaskId: "parent" }],
  });
  assert.equal(groups[1].tasks[0].path, "项目 / 任务parent");
});

test("long work sorts undated tasks consistently and moves overdue with changed due date", () => {
  const tasks = [task("10", { estimatedCompletionDate: null }),
    task("2", { estimatedCompletionDate: null }),
    task("1", { estimatedCompletionDate: "2026-10-31" })];
  assert.deepEqual(personalLongTaskGroups(tasks, "2026-11-01")[1].tasks.map((entry) => entry.task.id), ["2", "10"]);
  tasks[2].estimatedCompletionDate = "2026-11-08";
  assert.deepEqual(personalLongTaskGroups(tasks, "2026-11-01")[0].tasks, []);
  assert.deepEqual(personalLongTaskGroups(tasks, "2026-11-01")[1].tasks.map((entry) => entry.task.id), ["1", "2", "10"]);
});
