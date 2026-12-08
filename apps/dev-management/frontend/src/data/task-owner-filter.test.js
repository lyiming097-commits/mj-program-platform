import assert from "node:assert/strict";
import test from "node:test";

import {
  ALL_TASK_OWNERS,
  buildTaskOwnerFilterOptions,
  createTaskOwnerFilterController,
  taskOwnerFilterValue,
} from "./task-owner-filter.js";

test("task owner filter defaults to the signed-in user", () => {
  assert.equal(taskOwnerFilterValue(42), "owner:42");
  assert.equal(taskOwnerFilterValue(""), ALL_TASK_OWNERS);
  assert.equal(taskOwnerFilterValue(null), ALL_TASK_OWNERS);
});

test("signed-in user remains selectable before the employee directory loads", () => {
  assert.deepEqual(buildTaskOwnerFilterOptions([], { userId: 42, name: "张三" }), [
    { value: ALL_TASK_OWNERS, label: "全部员工" },
    {
      value: "owner:42",
      label: "我的任务（张三）",
      keywords: "员工 负责人 我的任务 张三 42",
    },
  ]);
});

test("employee directory entry is marked as the signed-in user without duplication", () => {
  const options = buildTaskOwnerFilterOptions([
    { value: "42", label: "张三", keywords: "研发部" },
    { value: "77", label: "李四", keywords: "交付部" },
  ], { userId: "42", name: "张三" });

  assert.equal(options.filter((option) => option.value === "owner:42").length, 1);
  assert.equal(options[1].label, "我的任务（张三）");
  assert.match(options[1].keywords, /我的任务/);
});

test("late session data applies once and never overrides a manual owner selection", () => {
  const lateSession = createTaskOwnerFilterController(null);
  assert.equal(lateSession.initialValue, ALL_TASK_OWNERS);
  assert.equal(lateSession.applyUser(42), "owner:42");
  assert.equal(lateSession.applyUser(42), null);

  const manuallyChanged = createTaskOwnerFilterController(null);
  manuallyChanged.markUserSelected();
  assert.equal(manuallyChanged.applyUser(42), null);
});
