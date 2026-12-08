import assert from "node:assert/strict";
import test from "node:test";
import { constrainTodoTimelineCollapsedIds, todoTimelineTodayCollapsedIds } from "./taskTodoTimelineFocus.js";

const time = (id, timelineType, children) => ({ id, timelineProjection: true, timelineType, children });
const category = (id) => ({ id, timelineProjection: true, timelineType: "category", children: [{ id: `${id}-task` }] });
const tree = { id: "root", children: [
  time("2026", "year", [
    time("oct", "month", [
      time("week41", "week", [time("thu", "day", [category("a"), category("b")]), time("fri", "day", [category("c")])]),
      time("week42", "week", [time("mon", "day", [category("d")])]),
    ]),
    time("nov", "month", [time("week45", "week", [time("nov-mon", "day", [category("e")])])]),
  ]),
  time("2027", "year", [time("jan", "month", [time("week1", "week", [time("jan-mon", "day", [category("f")])])])]),
] };
const initiallyCollapsed = new Set(["fri", "week42", "mon", "nov", "week45", "nov-mon", "2027", "jan", "week1", "jan-mon", "a", "b", "c", "d", "e", "f"]);

test("opening another date closes the old time branch without folding its categories", () => {
  const before = new Set(initiallyCollapsed);
  before.delete("a");
  before.delete("b");
  const requested = new Set(before);
  requested.delete("fri");
  const next = constrainTodoTimelineCollapsedIds(tree, requested, before);
  assert.equal(next.has("thu"), true);
  assert.equal(next.has("fri"), false);
  for (const id of ["2026", "oct", "week41", "a", "b"]) assert.equal(next.has(id), false);
  assert.equal(before.has("thu"), false, "the input state is unchanged");
});

test("switching weeks, months and years retains a single calendar path", () => {
  let before = new Set(initiallyCollapsed);
  for (const [target, old] of [["week42", "week41"], ["nov", "oct"], ["2027", "2026"]]) {
    const requested = new Set(before);
    requested.delete(target);
    const next = constrainTodoTimelineCollapsedIds(tree, requested, before);
    assert.equal(next.has(target), false);
    assert.equal(next.has(old), true);
    assert.equal(next.has("thu"), true);
    before = next;
  }
});

test("categories can be expanded concurrently", () => {
  const requested = new Set(initiallyCollapsed);
  requested.delete("a");
  requested.delete("b");
  assert.deepEqual(constrainTodoTimelineCollapsedIds(tree, requested, initiallyCollapsed), requested);
});

test("week selection keeps day roots independently folded without opening other weeks", () => {
  const options = { weekSelectionId: "week41" };
  const expanded = new Set(initiallyCollapsed);
  expanded.delete("fri");
  assert.deepEqual(constrainTodoTimelineCollapsedIds(tree, expanded, initiallyCollapsed, options), expanded);
  const folded = new Set(expanded);
  folded.add("thu");
  folded.add("fri");
  assert.deepEqual(constrainTodoTimelineCollapsedIds(tree, folded, expanded, options), folded,
    "all dates may be closed while the chosen week stays open");
  const reopened = new Set(folded);
  reopened.delete("fri");
  assert.deepEqual(constrainTodoTimelineCollapsedIds(tree, reopened, folded, options), reopened);
  const singleDay = constrainTodoTimelineCollapsedIds(tree, expanded, null);
  assert.equal(singleDay.has("thu"), false);
  assert.equal(singleDay.has("fri"), true, "single-day focus still permits only one open day");
});

test("folding and reopening a time parent retains its chosen descendants", () => {
  const requested = new Set(initiallyCollapsed);
  requested.add("week41");
  const folded = constrainTodoTimelineCollapsedIds(tree, requested, initiallyCollapsed);
  assert.equal(folded.has("week41"), true);
  assert.equal(folded.has("thu"), false);
  const reopened = new Set(folded);
  reopened.delete("week41");
  assert.deepEqual(constrainTodoTimelineCollapsedIds(tree, reopened, folded), initiallyCollapsed);
});

test("old saved states with multiple open time branches are normalized", () => {
  const next = constrainTodoTimelineCollapsedIds(tree, new Set());
  for (const id of ["2026", "oct", "week41", "thu"]) assert.equal(next.has(id), false);
  for (const id of ["fri", "week42", "mon", "nov", "2027", "jan-mon"]) assert.equal(next.has(id), true);
  for (const id of ["a", "b", "c", "d", "e", "f"]) assert.equal(next.has(id), false);
});

test("explicitly unavailable branches stay folded despite saved or indirect openings", () => {
  const tree = time("month", "month", [
    time("this-week", "week", [time("today", "day", [category("current")]),
      { ...time("tomorrow", "day", [category("future")]), timelineUnavailable: true }]),
    { ...time("next-week", "week", [time("next-monday", "day", [])]), timelineUnavailable: true },
  ]);
  const next = constrainTodoTimelineCollapsedIds(tree, new Set());
  assert.equal(next.has("tomorrow"), true);
  assert.equal(next.has("next-week"), true);
  assert.equal(next.has("today"), false);
  const requested = new Set(next);
  requested.delete("tomorrow");
  assert.equal(constrainTodoTimelineCollapsedIds(tree, requested, next).has("tomorrow"), true);
});

test("indirect opening reveals the new path and closes the old path", () => {
  const requested = new Set(initiallyCollapsed);
  requested.delete("jan-mon");
  const next = constrainTodoTimelineCollapsedIds(tree, requested, initiallyCollapsed);
  for (const id of ["2027", "jan", "week1", "jan-mon"]) assert.equal(next.has(id), false);
  for (const id of ["2026", "oct", "week41", "thu"]) assert.equal(next.has(id), true);
});

test("Today reveals only the day's direct children and folds all descendants, preserving other roots", () => {
  const calendar = { id: "calendar", children: [
    time("month-picker", "month", [
      time("this-week", "week", [
        time("today", "day", [
          { ...category("today-label"), children: [category("nested-label")] },
          category("other-label"),
          { id: "direct-task", children: [{ id: "subtask" }] },
        ]),
        time("tomorrow", "day", [category("tomorrow-label")]),
      ]),
      time("next-week", "week", [time("next-day", "day", [category("next-label")])]),
    ]),
  ] };
  const before = new Set(["personal-root", "calendar", "month-picker", "this-week", "today", "today-label", "other-label"]);
  const next = todoTimelineTodayCollapsedIds(calendar, before, "today");
  for (const id of ["calendar", "month-picker", "this-week", "today"]) {
    assert.equal(next.has(id), false, `${id} opens`);
  }
  for (const id of ["today-label", "other-label", "nested-label", "direct-task", "tomorrow", "tomorrow-label", "next-week", "next-day", "next-label"]) {
    assert.equal(next.has(id), true, `${id} is folded, including hidden descendants`);
  }
  assert.equal(next.has("personal-root"), true);
  assert.equal(next.has("others-root"), false);
  assert.equal(before.has("calendar"), true, "the prior state is not mutated");
  assert.deepEqual(constrainTodoTimelineCollapsedIds(calendar, next, before), next, "calendar focus keeps exactly today's path");
});

test("Today leaves folding unchanged if the requested date no longer exists", () => {
  assert.deepEqual(todoTimelineTodayCollapsedIds(tree, initiallyCollapsed, "missing"), initiallyCollapsed);
});
