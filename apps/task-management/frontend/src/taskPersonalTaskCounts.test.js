import assert from "node:assert/strict";
import test from "node:test";
import { personalTaskUnfinishedCounts } from "./taskPersonalTaskCounts.js";

const today = "2026-10-21";
const task = (id, extra = {}) => ({ id, isTask: true, content: id,
  createdBy: "me", personalWorkOwnerId: "me", assigneeUserId: "me", workflowStage: "processing", ...extra });
const tasks = [task("future", { startDate: "2027-01-01" }),
  task("done", { workflowStage: "completed" }), task("stopped", { workflowStage: "terminated" }),
  task("incoming", { createdBy: "other", personalWorkOwnerId: "", originScope: "company" }),
  task("arranged", { createdBy: "other", personalWorkOwnerId: "", originScope: "company" }),
  task("waiting", { workflowStage: "pending_confirmation" }), task("label", { isTask: false })];
const options = { currentUserId: "me", versions: [{ effectiveDate: "0001-01-01", sharedTree: true,
  categories: [{ id: "original", name: "本体", contentTaskId: "future", displayType: "task", isOriginal: true },
    { id: "reference", name: "引用", contentTaskId: "future", displayType: "task", isOriginal: false },
    { id: "manual", name: "整理位置" }, { id: "pure", name: "纯标签" }],
  taskCategories: [], taskPlacements: [{ taskId: "future", hidden: true },
    { taskId: "arranged", categoryId: "manual" }, { taskId: "waiting", parentTaskId: "done" }],
}] };

test("complete collections count identities once, including future and nested work but excluding terminal tasks and labels", () => {
  const original = structuredClone({ tasks, options });
  assert.deepEqual(personalTaskUnfinishedCounts([...tasks, tasks[0]], today, options), { all: 2, incoming: 2, outgoing: 0 });
  assert.deepEqual({ tasks, options }, original, "counting must not mutate tasks or placements");
  assert.deepEqual(personalTaskUnfinishedCounts(tasks, today, { ...options,
    fullTree: false, includeIncoming: false, activeMonth: "2027-01", fullTreeDate: "2027-01-01",
    calendarRange: { start: "2027-01-01", end: "2027-01-31" },
  }), { all: 2, incoming: 2, outgoing: 0 }, "navigation cannot limit the complete collections");
});

test("completion, restart and conversion update the counts, with zero retained for empty collections", () => {
  const changed = structuredClone(tasks);
  changed.find((item) => item.id === "future").workflowStage = "completed";
  changed.find((item) => item.id === "arranged").workflowStage = "terminated";
  changed.find((item) => item.id === "waiting").isTask = false;
  assert.deepEqual(personalTaskUnfinishedCounts(changed, today, options), { all: 0, incoming: 1, outgoing: 0 });
  changed.find((item) => item.id === "arranged").workflowStage = "processing";
  assert.deepEqual(personalTaskUnfinishedCounts(changed, today, options), { all: 0, incoming: 2, outgoing: 0 });
  assert.deepEqual(personalTaskUnfinishedCounts([], today, options), { all: 0, incoming: 0, outgoing: 0 });
});

test("separate plan and manual memo counts follow positions and count references once per entry", () => {
  const rows = [task("outside"), task("inside"), task("received", { createdBy: "other" }),
    task("ended", { workflowStage: "completed" })];
  const state = { effectiveDate: "0001-01-01", sharedTree: true, categories: [
    { id: "memo", name: "改名备忘录", defaultRole: "memo" },
    { id: "inbox", name: "自动收纳", defaultRole: "incoming", parentId: "memo" },
    { id: "copy", name: "引用", contentTaskId: "inside", displayType: "task", parentId: "memo" },
  ], taskPlacements: [{ taskId: "outside", inDay: true }, { taskId: "inside", categoryId: "memo" },
    { taskId: "received", categoryId: "inbox" }, { taskId: "ended", categoryId: "memo" }] };
  const settings = { currentUserId: "me", masterTree: true, separateMemo: true, versions: [state] };
  const counts = personalTaskUnfinishedCounts(rows, today, settings);
  assert.equal(counts.master, 1);
  assert.equal(counts.memo, 1);
  state.taskPlacements.find(row => row.taskId === "inside").categoryId = "";
  state.taskPlacements.find(row => row.taskId === "inside").inDay = true;
  const moved = personalTaskUnfinishedCounts(rows, today, settings);
  assert.equal(moved.master, 2);
  assert.equal(moved.memo, 1, "the other explicit occurrence remains in memo");
  state.taskPlacements.find(row => row.taskId === "received").categoryId = "memo";
  assert.equal(personalTaskUnfinishedCounts(rows, today, settings).memo, 2,
    "a task moved out of intake into manual memo counts regardless of creator");
});

test("legacy intake is not included in plan or memo counts", () => {
  const rows = [task("mine"), task("received", { createdBy: "other" })];
  const state = { effectiveDate: "0001-01-01", sharedTree: true,
    categories: [{ id: "inbox", defaultRole: "incoming", name: "收纳" }],
    taskPlacements: [{ taskId: "mine", inDay: true }, { taskId: "received", categoryId: "inbox" }] };
  const counts = personalTaskUnfinishedCounts(rows, today, {
    currentUserId: "me", masterTree: true, separateMemo: true, legacyMemo: true, versions: [state],
  });
  assert.equal(counts.master, 1);
  assert.equal(counts.memo, 0);
});
