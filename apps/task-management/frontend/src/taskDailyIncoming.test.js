import assert from "node:assert/strict";
import test from "node:test";
import { dailyIncomingDate, dailyIncomingByDate, pinDailyIncomingLast } from "./taskDailyIncoming.js";
import { buildTaskTodoTimelineProjection } from "./taskTodoTimelineProjection.js";

const today = "2026-11-09";
const task = (id, extra = {}) => ({ id, isTask: true, createdByUserId: "other", assigneeUserId: "me",
  content: `任务${id}`, createdAt: "2026-11-01T01:00:00Z", assigneeAssignedAt: "2026-11-08T16:30:00Z",
  workflowStage: "processing", canViewDetails: true, ...extra });
const state = { effectiveDate: today, dailyArrangement: true, dateOnly: true,
  categories: [], taskCategories: [], taskPlacements: [{ taskId: "1", inDay: true }] };
const day = (result, date = today) => result.years.flatMap((year) => year.months)
  .find((month) => month.key === date.slice(0, 7)).weeks.flatMap((week) => week.days).find((row) => row.date === date);

test("incoming uses assignment business date, with a conservative legacy creation fallback", () => {
  assert.equal(dailyIncomingDate(task("1")), today);
  assert.equal(dailyIncomingDate(task("1", { assigneeAssignedAt: "2026-11-08T15:59:00Z" })), "2026-11-08");
  assert.equal(dailyIncomingDate(task("1", { assigneeAssignedAt: "", updatedAt: today })), "2026-11-01");
  assert.equal(dailyIncomingDate({}), "");
  assert.equal(dailyIncomingDate({ assigneeAssignedAt: "invalid" }), "");
});

test("reminders include self-assigned work and respect responsibility, visibility and task identity", () => {
  const rows = [task("1"), task("1"), task("2", { createdByUserId: "me" }),
    task("3", { assigneeUserId: "other" }), task("4", { assigneeUserId: "" }),
    task("5", { isTask: false }), task("6", { canViewDetails: false }),
    task("7", { detailsRedacted: true }), task("8", { isDeleted: true }),
    task("9", { isProjectionContext: true }), task("10", { assigneeAssignedAt: "2026-11-10" })];
  assert.deepEqual(dailyIncomingByDate(rows, "me", today).get(today).map((row) => row.id), ["1", "2"]);
  assert.equal(dailyIncomingByDate(rows, "someone-else", today).size, 0);
});

test("automatic branch is separate from saved arrangements; dates and counts share one projection", () => {
  const rows = [task("1"), task("2", { workflowStage: "completed", timelineEndDate: today }),
    task("3", { workflowStage: "terminated", timelineEndDate: today })];
  const original = structuredClone(state);
  const result = buildTaskTodoTimelineProjection(rows, today, {
    versions: [state], dailyArrangements: true, currentUserId: "me", dailyIncomingTasks: rows,
    includeIncoming: false, activeMonth: "2026-11",
  });
  const current = day(result), inbox = current.categories.at(-1);
  assert.equal(inbox.dailyIncomingRoot, true);
  assert.equal(inbox.sortOrder, Number.MAX_SAFE_INTEGER);
  assert.deepEqual(inbox.entries.map((entry) => entry.id), ["1", "2", "3"]);
  assert.ok(inbox.entries.every((entry) => entry.isReference && !entry.isOriginal));
  assert.equal(current.taskCount, 3, "saved position plus reminder must not count twice");
  assert.equal(day(result, "2026-11-10").categories.at(-1).entries.length, 0);
  assert.equal(day(result, "2026-11-08").categories.at(-1).entries.length, 0);
  assert.deepEqual(state, original, "automatic reminder must not become a saved rollover seed");
  const tomorrow = buildTaskTodoTimelineProjection(rows, "2026-11-10", {
    versions: [state], dailyArrangements: true, currentUserId: "me", dailyIncomingTasks: rows,
    includeIncoming: false, activeMonth: "2026-11",
  });
  assert.equal(day(tomorrow, "2026-11-10").categories.at(-1).entries.length, 0);
  assert.equal(day(tomorrow).categories.at(-1).entries.length, 3, "historical receipt day remains browsable");
});

test("branch is opt-in and always follows draft nodes without reordering ordinary siblings", () => {
  const root = { children: [{ id: "a" }, { id: "inbox", timelineDailyInbox: true }, { id: "draft" }] };
  pinDailyIncomingLast(root);
  assert.deepEqual(root.children.map((node) => node.id), ["a", "draft", "inbox"]);
  const normal = buildTaskTodoTimelineProjection([task("1")], today, {
    versions: [state], dailyArrangements: true, currentUserId: "me", includeIncoming: false,
  });
  assert.equal(day(normal).categories.some((row) => row.dailyIncomingRoot), false);
});
