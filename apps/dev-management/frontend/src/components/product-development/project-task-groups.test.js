import assert from "node:assert/strict";
import test from "node:test";
import { projectTaskGroups, taskGroupLayout, moveTaskToGroup, moveTasksToGroup } from "./project-task-groups.js";

const tasks = [
  { id: 1, sortOrder: 1, status: "未开始", fixed: true },
  { id: 2, sortOrder: 0, status: "完成", completedAt: "2026-11-01", taskGroupId: 10 },
  { id: 3, sortOrder: 0, status: "进行中", taskGroupId: 10 },
  { id: 4, sortOrder: 1, status: "延期完成", completedAt: "2026-11-02" },
];
const definitions = [{ id: 10, name: "设计", sortOrder: 0 }, { id: 11, name: "空组", sortOrder: 1 }];
const ids = groups => groups.map(group => group.tasks.map(task => task.id));

test("groups include empty groups and put completed tasks last within their own group", () => {
  const groups = projectTaskGroups(tasks, definitions);
  assert.deepEqual(ids(groups), [[1, 4], [3, 2], []]);
  assert.deepEqual(taskGroupLayout(groups), [
    { id: null, taskIds: [1, 4], completedTaskIds: [4] },
    { id: 10, taskIds: [3, 2], completedTaskIds: [2] },
    { id: 11, taskIds: [], completedTaskIds: [] },
  ]);
});

test("moving fixed and completed tasks appends in the matching partition without mutating input", () => {
  const groups = projectTaskGroups(tasks, definitions);
  assert.deepEqual(ids(moveTaskToGroup(groups, 1, 10)), [[4], [3, 1, 2], []]);
  assert.deepEqual(ids(moveTaskToGroup(groups, 4, 10)), [[1], [3, 2, 4], []]);
  assert.deepEqual(ids(moveTaskToGroup(groups, 1, 11)), [[4], [3, 2], [1]]);
  assert.deepEqual(ids(groups), [[1, 4], [3, 2], []]);
  assert.equal(groups[0].tasks[0].fixed, true);
});

test("moving a multi-selection preserves picker order, appends by completion partition and skips target members", () => {
  const groups = projectTaskGroups(tasks, definitions);
  const moved = moveTasksToGroup(groups, [1, 2, 4, 1], 10);
  assert.deepEqual(ids(moved), [[], [3, 1, 2, 4], []]);
  assert.deepEqual(taskGroupLayout(moved), [
    { id: null, taskIds: [], completedTaskIds: [] },
    { id: 10, taskIds: [3, 1, 2, 4], completedTaskIds: [2, 4] },
    { id: 11, taskIds: [], completedTaskIds: [] },
  ]);
  assert.deepEqual(ids(groups), [[1, 4], [3, 2], []]);
  assert.equal(moveTasksToGroup(moved, [3, 1, 2, 4], 10), moved, "already-targeted tasks do not get reordered");
  assert.equal(moveTasksToGroup(groups, [1, 4], 99), groups, "unknown target leaves the layout unchanged");
});

test("row drops honor before/after only in the matching completion partition", () => {
  const groups = projectTaskGroups(tasks, definitions);
  assert.deepEqual(ids(moveTaskToGroup(groups, 1, 10, {}, 3, "before")), [[4], [1, 3, 2], []]);
  assert.deepEqual(ids(moveTaskToGroup(groups, 1, 10, {}, 2, "after")), [[4], [3, 1, 2], []]);
  assert.deepEqual(ids(moveTaskToGroup(groups, 4, 10, {}, 3, "before")), [[1], [3, 2, 4], []]);
  assert.equal(moveTaskToGroup(groups, 1, 99), groups);
  assert.equal(moveTaskToGroup(groups, 1, null, {}, 1), groups);
});

test("completing, cancelling and completing again preserves group and completion ordering", () => {
  const source = structuredClone(tasks);
  source[2] = { ...source[2], status: "提前完成", completedAt: "2026-11-03" };
  assert.deepEqual(ids(projectTaskGroups(source, definitions)), [[1, 4], [2, 3], []]);
  source[1] = { ...source[1], status: "进行中", completedAt: "" };
  assert.deepEqual(ids(projectTaskGroups(source, definitions)), [[1, 4], [2, 3], []]);
  source[1] = { ...source[1], status: "完成", completedAt: "2026-11-04" };
  assert.deepEqual(ids(projectTaskGroups(source, definitions)), [[1, 4], [3, 2], []]);
});
