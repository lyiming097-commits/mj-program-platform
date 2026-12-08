import test from "node:test";
import assert from "node:assert/strict";
import { outgoingTaskGroups, outgoingUnfinishedCount } from "./taskTodoOutgoing.js";

const task = (id, extra = {}) => ({ id, isTask: true, createdBy: "me", canViewDetails: true,
  assignees: [{ userId: "other", userName: "张三" }], workflowState: "processing", ...extra });

test("outgoing work groups department sources by view and other sources by recipient", () => {
  const groups = outgoingTaskGroups([
    task("department", { sourceScope: "department", sourceDepartmentId: "7",
      assignees: [{ userId: "other", userName: "张三" }, { userId: "another", userName: "李四" }] }),
    task("personal", { sourceScope: "person" }),
    task("company", { sourceScope: "company", assignees: [{ userId: "another", userName: "李四" }] }),
  ], "me", new Map([["7", "产品部"]]));
  assert.deepEqual(groups.map((group) => [group.key, group.name, group.tasks.map((row) => row.id)]), [
    ["department:7", "产品部", ["department"]],
    ["person:another", "李四", ["company"]],
    ["person:other", "张三", ["personal"]],
  ]);
});

test("outgoing excludes self-only, unassigned, foreign, and redacted tasks; count deduplicates", () => {
  const groups = outgoingTaskGroups([
    task("multi", { assignees: [{ userId: "other", userName: "张三" },
      { userId: "another", userName: "李四" }] }),
    task("done", { workflowState: "completed" }),
    task("self", { assignees: [{ userId: "me" }] }),
    task("empty", { assignees: [] }),
    task("foreign", { createdBy: "someone" }),
    task("private", { canViewDetails: false }),
  ], "me");
  assert.deepEqual(new Set(groups.flatMap((group) => group.tasks.map((row) => row.id))), new Set(["multi", "done"]));
  assert.equal(outgoingUnfinishedCount(groups, "2026-11-01"), 1);
});
