import assert from "node:assert/strict";
import test from "node:test";
import { buildTaskTodoTimelineProjection, todoTimelineStateForDate, applyTodoTimelineMutation } from "./taskTodoTimelineProjection.js";
import { buildTodoTimelineSearchIndex } from "./taskTodoTimelineSearch.js";

const today = "2026-11-06";
const task = (id, extra = {}) => ({ id, content: `任务${id}`, isTask: true, workflowStage: "processing",
  createdByUserId: "me", personalWorkOwnerId: "me", assigneeUserId: "me", ...extra });
const version = (date, extra = {}) => ({ effectiveDate: date, version: 1, dailyArrangement: true,
  dateOnly: true, sharedTree: false, categories: [], taskCategories: [], taskPlacements: [], ...extra });
const options = (versions) => ({ versions, currentUserId: "me", dailyArrangements: true,
  masterTree: true, activeMonth: "2026-11" });
const day = (projection, date) => projection.years.flatMap((y) => y.months.flatMap((m) => m.weeks.flatMap((w) => w.days)))
  .find((row) => row.date === date && row.inMonth);

test("empty labels retain their position and child branches in daily documents", () => {
  const projection = buildTaskTodoTimelineProjection([task("1")], today, options([version(today, {
    categories: [{ id: "blank", name: "" }, { id: "child", name: "下级", parentId: "blank" }],
    taskPlacements: [{ taskId: "1", categoryId: "child", inDay: true, isOriginal: true }],
  })]));
  const blank = day(projection, today).categories.find(row => row.id === "blank");
  assert.equal(blank.name, "");
  assert.equal(blank.children[0].id, "child");
  assert.equal(blank.children[0].entries[0].id, "1");
});

test("only saved arrangements display; business dates and collection tasks cannot populate empty dates", () => {
  const tasks = [task("1", { startDate: "2026-11-01", estimatedCompletionDate: "2026-11-30" }), task("2")];
  const projection = buildTaskTodoTimelineProjection(tasks, today, options([
    version(today, { taskPlacements: [{ taskId: "1", inDay: true, isOriginal: true }] })]));
  assert.deepEqual(day(projection, today).visibleTaskIds, ["1"]);
  for (const date of ["2026-11-01", "2026-11-05", "2026-11-07", "2026-11-30"]) {
    assert.deepEqual(day(projection, date).visibleTaskIds, [], date);
  }
  const entries = projection.taskInstances.filter((entry) => entry.effectiveDate === today);
  assert.equal(entries[0].isOriginal, true);
});

test("all saved labels and terminal/unstarted context stay visible independently of their dates", () => {
  const tasks = [task("1", { workflowStage: "completed", timelineEndDate: "2026-11-05" }),
    task("2", { startDate: "2026-12-01" })];
  const projection = buildTaskTodoTimelineProjection(tasks, today, options([version(today, {
    categories: [{ id: "10", name: "当天笔记", startDate: "2026-11-01" },
      { id: "11", name: "已完成父级", contentTaskId: "1", displayType: "task", isOriginal: false }],
    taskPlacements: [{ taskId: "2", categoryId: "11", isOriginal: true }],
  })]));
  assert.deepEqual(day(projection, today).visibleTaskIds.sort(), ["1", "2"]);
  assert.equal(day(projection, today).categories.some((row) => row.name === "当天笔记"), true);
  const reference = projection.taskInstances.find((entry) => entry.effectiveDate === today && entry.timelineNodeId === "11");
  assert.equal(reference.isReference, true);
  assert.equal(day(projection, "2026-11-07").categories.length, 0);
});

test("collection and dates select different structures; empty day revision belongs to that day", () => {
  const baseline = { effectiveDate: "0001-01-01", sharedTree: true, version: 8, categories: [{ id: "1", name: "合集" }] };
  const versions = [baseline, version(today)];
  assert.equal(todoTimelineStateForDate(options(versions), today).dailyArrangement, true);
  assert.equal(todoTimelineStateForDate({ versions }, today).sharedTree, true);
  const empty = todoTimelineStateForDate(options(versions), "2026-11-07");
  assert.equal(empty.effectiveDate, "2026-11-07");
  assert.equal(empty.version, 0);
  assert.deepEqual(empty.categories, []);
});

test("a move response replaces both dates atomically and keeps the collection", () => {
  const baseline = { effectiveDate: "0001-01-01", version: 8, sharedTree: true, categories: [], taskPlacements: [], taskCategories: [] };
  const old = version("2026-11-05", { taskPlacements: [{ taskId: "1", inDay: true, isOriginal: true }] });
  const result = applyTodoTimelineMutation(options([baseline, old]), { timelineVersion: version(today, {
    taskPlacements: old.taskPlacements, preservedVersions: [version("2026-11-05", { version: 2 })] }) }, today);
  assert.equal(result.todoTimelineVersions.find((row) => row.sharedTree).version, 8);
  assert.equal(result.todoTimelineVersions.find((row) => row.effectiveDate === "2026-11-05").taskPlacements.length, 0);
  assert.equal(result.todoTimelineVersions.find((row) => row.effectiveDate === today).taskPlacements.length, 1);
});

test("date search indexes only arranged occurrences, including undated shared tasks", () => {
  const index = buildTodoTimelineSearchIndex([task("1"), task("2")], today,
    options([version(today, { taskPlacements: [{ taskId: "1", inDay: true, isOriginal: false }] })]));
  const results = index.filter((row) => row.result.kind === "task");
  assert.equal(results.length, 1);
  assert.equal(results[0].result.title, "任务1");
});
