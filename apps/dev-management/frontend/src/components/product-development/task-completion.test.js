import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import {
  TASK_COMPLETED_STATUSES, isTaskCompleted, taskCalendarDate, taskGroupingDate,
  taskStatusLabel, taskTimeBucket, isCompletedTaskOlderThanDays,
} from "./task-completion.js";
import { groupTasksByProject } from "./task-project-groups.js";
import { taskStatusHighlightedSurface, taskStatusToneClass } from "./task-status-tone.js";

test("all completion results share semantics but preserve display and tones", () => {
  for (const status of TASK_COMPLETED_STATUSES) {
    assert.equal(isTaskCompleted({ status }), true);
    assert.equal(isTaskCompleted(status, { completedStatus: "完成" }), true);
  }
  assert.equal(isTaskCompleted("进行中"), false);
  assert.equal(isTaskCompleted("已完成", { completedStatus: "已完成" }), true);
  assert.equal(taskStatusLabel("完成"), "已完成");
  assert.equal(taskStatusLabel("提前完成"), "提前完成");
  assert.equal(taskStatusLabel("延期完成"), "延期完成");
  assert.equal(taskStatusHighlightedSurface("提前完成"), taskStatusHighlightedSurface("完成"));
  assert.equal(taskStatusHighlightedSurface("延期完成"), taskStatusHighlightedSurface("阻塞"));
  assert.equal(taskStatusToneClass("提前完成"), taskStatusToneClass("完成"));
  assert.equal(taskStatusToneClass("延期完成"), taskStatusToneClass("阻塞"));
});

test("timestamp normalization consistently uses Beijing dates", () => {
  assert.equal(taskCalendarDate("2026-10-10T15:59:59Z"), "2026-10-10");
  assert.equal(taskCalendarDate("2026-10-10T16:00:00Z"), "2026-10-11");
  assert.equal(taskCalendarDate("2026-10-11T00:00:00+08:00"), "2026-10-11");
  assert.equal(taskCalendarDate("2026-10-10"), "2026-10-10");
  for (const input of [null, "", "invalid", "2026-02-30"]) assert.equal(taskCalendarDate(input), "");
});

test("completion date replaces deadline for grouping and sorting with a historical fallback", () => {
  const now = new Date("2026-10-14T12:00:00Z");
  for (const status of TASK_COMPLETED_STATUSES) {
    const task = { status, due: "2026-11-01", completedAt: "2026-10-14" };
    assert.equal(taskGroupingDate(task), "2026-10-14");
    assert.equal(taskTimeBucket(task, undefined, now), "本周");
    assert.equal(taskTimeBucket({ ...task, completedAt: "2026-10-01" }, undefined, now), "早期");
    assert.equal(taskGroupingDate({ ...task, completedAt: "" }), "2026-11-01");
  }
  assert.equal(taskGroupingDate({ status: "进行中", due: "2026-11-01", completedAt: "2026-10-14" }), "2026-11-01");
  assert.equal(taskTimeBucket({ status: "进行中", due: "2026-11-01" }, undefined, now), "次月");
  assert.equal(taskTimeBucket({ status: "完成" }, undefined, now), "后期");
});

test("week, month and year boundaries retain existing time buckets", () => {
  const task = (completedAt) => ({ status: "延期完成", due: "2027-03-01", completedAt });
  for (const [now, date, expected] of [
    ["2026-10-11T15:59:59Z", "2026-10-05", "本周"],
    ["2026-10-11T16:00:00Z", "2026-10-05", "早期"],
    ["2026-11-01T12:00:00Z", "2026-10-26", "本周"],
    ["2026-12-31T12:00:00Z", "2027-01-03", "本周"],
    ["2026-12-31T12:00:00Z", "2027-01-04", "次月"],
    ["2026-10-14T12:00:00Z", "2026-10-19", "本月"],
    ["2026-10-14T12:00:00Z", "2026-12-01", "后期"],
  ]) assert.equal(taskTimeBucket(task(date), undefined, new Date(now)), expected);
});

test("30 day hiding covers every completed result and does not invent historical dates", () => {
  const now = new Date("2026-10-31T16:00:00Z"); // 北京 11 月 1 日
  for (const status of TASK_COMPLETED_STATUSES) {
    assert.equal(isCompletedTaskOlderThanDays({ status, completedAt: "2026-10-01", due: "2027-01-01" }, 30, undefined, now), true);
    assert.equal(isCompletedTaskOlderThanDays({ status, completedAt: "2026-10-02" }, 30, undefined, now), false);
    assert.equal(isCompletedTaskOlderThanDays({ status, due: "2026-10-01" }, 30, undefined, now), true);
    assert.equal(isCompletedTaskOlderThanDays({ status }, 30, undefined, now), false);
  }
  assert.equal(isCompletedTaskOlderThanDays({ status: "进行中", due: "2026-01-01" }, 30, undefined, now), false);
});

test("project counts exclude every completed result while keeping those tasks in the table", () => {
  const tasks = [...TASK_COMPLETED_STATUSES, "进行中"].map((status, id) => ({ id, projectId: 1, stageId: 10, status }));
  const [group] = groupTasksByProject(tasks, [{ id: 1, stages: [{ id: 10 }] }], { completedStatus: "完成" });
  assert.equal(group.openCount, 1);
  assert.equal(group.items.length, TASK_COMPLETED_STATUSES.length + 1);
});

test("both task surfaces use server results, automatic status options and complete-family checks", () => {
  const read = (name) => readFileSync(new URL(name, import.meta.url), "utf8");
  const tasks = read("TasksBoard.vue");
  const projects = read("ProjectsBoard.vue");
  const table = read("TaskManagementTable.vue");
  for (const source of [tasks, projects, table]) {
    assert.match(source, /isTaskCompleted/);
    assert.doesNotMatch(source, /task\.status (?:===|!==) (?:taskWorkflow\.)?completedStatus/);
    assert.doesNotMatch(source, /\.completedAt =/);
  }
  for (const source of [tasks, projects]) {
    assert.match(source, /disabled: completed\(status\) && status !== taskWorkflow\.completedStatus/);
  }
  assert.match(tasks, /replaceTask\(saved\);[\s\S]*expandSavedTaskPath\(savedTask\)/);
  assert.match(tasks, /isInlineTaskFieldSaving\(task, field\)\) return/);
  assert.match(projects, /filter\(\(task\) => !completed\(task\)\)/);
});
