import assert from "node:assert/strict";
import test from "node:test";
import { filterPersonalTaskTree, selectPersonalTaskFilters } from "./taskPersonalTaskFilters.js";
import { personalTaskGroupMoveError } from "./taskPersonalTaskGroups.js";

const today = "2026-11-02";
const task = (id, horizon = "short", children = [], extra = {}) => ({ id, taskId: id, kind: "task",
  planningHorizon: horizon, workflowStage: "processing", startDate: today, children, ...extra });
const label = (id, children = []) => ({ id, kind: "category", children });
const root = (children) => ({ id: "root", timelinePersonalTaskRoot: true, children });
const ids = (node) => [node.id, ...(node.children || []).flatMap(ids)];
const project = (tree, filters = {}) => filterPersonalTaskTree(tree, { today, ...filters });

test("saved legacy short/long filters cannot hide tasks after switching to free-text labels", () => {
  const tree = root([task("short"), task("long", "long"), label("note")]);
  for (const selection of ["timelineAllSelected", "timelineIncomingSelected"]) {
    for (const horizon of ["short", "long"]) {
      const selected = selectPersonalTaskFilters({ timelineCalendar: true, [selection]: true,
        children: [tree] }, { status: "active", horizon }, today);
      assert.deepEqual(ids(selected.children[0]), ids(tree));
      assert.equal(selected.timelinePersonalTaskFilters.horizon, "all");
    }
  }
});

test("assignment sources filter independent branches and preserve memo outside task filters", () => {
  const collection = { ...root([label("department", [task("active"),
    task("archived", "long", [], { workflowStage: "completed", timelineEndDate: "2026-11-01" }),
    task("future", "short", [], { startDate: "2026-11-03" })])]),
    title: "他人交办我的", timelineIncomingGroup: true };
  assert.deepEqual(ids(project(collection)), ["root", "department", "active"]);
  assert.deepEqual(ids(project(collection, { status: "archived" })), ["root", "department", "archived"]);
  assert.deepEqual(ids(project(collection, { status: "not_started" })), ["root", "department", "future"]);
  assert.deepEqual(ids(project(collection, { status: "archived", horizon: "short" })), ["root"]);
  const memo = label("scope-root:memo", [task("memo")]);
  for (const selection of ["timelineAllSelected", "timelineIncomingSelected"]) {
    const selected = selectPersonalTaskFilters({ timelineCalendar: true, [selection]: true,
      children: [collection, memo] }, { status: "archived", horizon: "all" }, today);
    assert.equal(selected.children[1], memo);
    assert.deepEqual(selected.timelinePersonalTaskFilters.statuses.map(({ count }) => count), [3, 1, 1, 1]);
  }
});

test("a horizon selects seeds, carries all descendants and ancestor paths, but never ancestor siblings", () => {
  const input = root([label("project", [task("short-parent", "short", [task("long-child", "long", [label("note")])]),
    task("short-sibling"), task("long-sibling", "long")]), label("pure")]);
  const snapshot = structuredClone(input);
  assert.deepEqual(ids(project(input, { horizon: "long" })),
    ["root", "project", "short-parent", "long-child", "note", "long-sibling"]);
  assert.deepEqual(ids(project(input, { horizon: "short" })),
    ["root", "project", "short-parent", "long-child", "note", "short-sibling", "pure"]);
  assert.deepEqual(project(input, { status: "all" }), input);
  assert.deepEqual(input, snapshot);
});

test("status and horizon intersect before any context is carried", () => {
  const input = root([task("started-short", "short", [task("future-long", "long", [], { startDate: "2026-11-03" }),
    task("started-long", "long")])]);
  assert.deepEqual(ids(project(input, { status: "not_started", horizon: "long" })),
    ["root", "started-short", "future-long"]);
  assert.deepEqual(ids(project(input, { status: "not_started", horizon: "short" })), ["root"]);
  assert.deepEqual(ids(project(input, { status: "active", horizon: "short" })), ids(input),
    "a started task still carries its future child");
});

test("not-started uses real today and excludes completed or terminated tasks", () => {
  const input = root([task("future", "short", [], { startDate: "2026-11-03" }),
    task("today", "short", [], { startDate: today }), task("undated", "short", [], { startDate: "" }),
    task("due-only", "short", [], { startDate: "", estimatedCompletionDate: "2026-11-20" }),
    task("review", "short", [], { workflowStage: "pending_confirmation" }),
    task("finished", "short", [], { workflowStage: "completed", startDate: "2026-11-20", timelineEndDate: today }),
    task("stopped", "long", [], { workflowStage: "terminated", startDate: "2026-11-20", timelineEndDate: today })]);
  assert.deepEqual(ids(project(input, { status: "not_started" })), ["root", "future", "undated", "due-only"]);
  assert.deepEqual(ids(project(input)), ["root", "today", "review", "finished", "stopped"]);
});

test("external work is filtered by the provider's stage even when dates say otherwise", () => {
  const external = (id, startDate, workflowState) => task(id, "short", [], { startDate, workflowState, recordOrigin: "external" });
  const tree = root([external("queued", "2020-01-01", "not_started"), external("working", "2030-01-01", "processing")]);
  assert.deepEqual(ids(project(tree, {status: "not_started"})), ["root", "queued"]);
  assert.deepEqual(ids(project(tree, {status: "active"})), ["root", "working"]);
});

test("archive keeps whole-branch and next-day semantics while status and horizon do not restrict carried context", () => {
  const ended = (id, date, horizon = "short") => task(id, horizon, [], { workflowStage: "completed", timelineEndDate: date });
  const input = root([label("mixed", [ended("old", "2026-11-01"), task("open")]),
    label("archived", [ended("archived-short", "2026-11-01"), ended("archived-long", "2026-11-01", "long")]),
    ended("today-done", today), ended("unknown", ""), label("pure", [label("empty")])]);
  assert.deepEqual(ids(project(input, { status: "archived", horizon: "long" })), ["root", "archived", "archived-long"]);
  assert.deepEqual(ids(project(input)), ["root", "mixed", "old", "open", "today-done", "unknown", "pure", "empty"]);
  input.children[0].children[1].workflowStage = "completed";
  input.children[0].children[1].timelineEndDate = "2026-11-01";
  assert.ok(ids(project(input, { status: "archived" })).includes("mixed"));
});

test("all preserves occurrence identity and allows combining branches without changing horizon or creating references", () => {
  const original = task("original", "short");
  const reference = { ...original, id: "reference", isReference: true };
  const input = root([original, reference, task("long", "long")]);
  const selected = project(input, { status: "all" });
  assert.equal(selected.children[0], original);
  assert.equal(selected.children[1], reference);
  assert.equal(personalTaskGroupMoveError([selected.children[0]], selected.children[2]), "");
  input.children[2].children.push(input.children.shift());
  assert.equal(original.planningHorizon, "short");
  assert.equal(original.isReference, undefined);
  assert.deepEqual(ids(project(input, { status: "all", horizon: "long" })), ["root", "long", "original"]);
});

test("drafts remain visible through restrictive filters; pure labels remain in active/all short/all only", () => {
  const input = root([label("pure"), label("path", [{ id: "draft", kind: "task", quickCreate: true }])]);
  assert.deepEqual(ids(project(input, { status: "archived", horizon: "long" })), ["root", "path", "draft"]);
  assert.deepEqual(ids(project(input)), ["root", "pure", "path", "draft"]);
});

test("all shows the complete tree, including empty label branches beside tasks; active keeps new labels visible", () => {
  const input = root([label("project", [task("task"), label("new-label", [label("child-label")])])]);
  assert.equal(project(input, { status: "all", horizon: "all" }), input);
  assert.deepEqual(ids(project(input)), ["root", "project", "task", "new-label", "child-label"]);
  assert.deepEqual(ids(project(input, { horizon: "long" })), ["root"]);
  assert.deepEqual(ids(project(root([task("long", "long", [label("note")])]), { horizon: "short" })), ["root"],
    "a task's attached label is carried context, not an independent pure-label tree");
});

test("calendar date and week bypass these filters; counts deduplicate references and include carried tasks", () => {
  const calendar = { id: "calendar", timelineCalendar: true, timelineAllSelected: true,
    timelineDayOptions: [{ date: today, taskCount: 12 }],
    children: [root([task("a", "short", [task("b", "long")]), { ...task("ref"), taskId: "a", isReference: true }])] };
  const all = selectPersonalTaskFilters(calendar, { status: "active", horizon: "short" }, today);
  assert.equal(all.timelinePersonalTaskFilters.statuses.find((item) => item.value === "active").count, 2);
  for (const weekSelected of [false, true]) {
    const date = { ...calendar, timelineAllSelected: false, timelineWeekSelected: weekSelected };
    assert.deepEqual(selectPersonalTaskFilters(date, { status: "archived", horizon: "long" }, today), date);
  }
  assert.deepEqual(all.timelineDayOptions, calendar.timelineDayOptions);
});
