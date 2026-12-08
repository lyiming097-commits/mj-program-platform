import assert from "node:assert/strict";
import { test } from "node:test";
import { buildTodoTimelineSearchIndex, searchTodoTimelineIndex } from "./taskTodoTimelineSearch.js";

test("reused search index preserves dated identities, ancestry and mixed text matching", () => {
  const tasks = [{ id: "1", content: "合同", detailText: "客户核对", assigneeUserName: "小明",
    startDate: "2026-10-13", workflowStage: "processing", personalWorkOwnerId: "me" }];
  const options = { currentUserId: "me", versions: [{ effectiveDate: "2026-10-14", dateOnly: true,
    categories: [{ id: "10", name: "本日安排" },
      { id: "11", name: "合同", parentId: "10", contentTaskId: "1", displayType: "task" },
      { id: "12", name: "合同", contentTaskId: "1", displayType: "task" }],
    taskPlacements: [{ taskId: "1", hidden: true }] }] };
  const index = buildTodoTimelineSearchIndex(tasks, "2026-10-14", options);
  const first = searchTodoTimelineIndex(index, ["合同"]);
  assert.deepEqual(searchTodoTimelineIndex(index, ["客户", "小明"]), first);
  assert.equal(first.filter((row) => row.nodeId.includes(":2026-10-14:")).length, 2);
  const nested = first.find((row) => row.nodeId.endsWith(":node:11"));
  assert.ok(nested.ancestorIds.includes("todo-timeline:category:2026-10:2026-10-14:10"));
  assert.ok(searchTodoTimelineIndex(index, ["本日安排"]).some((row) => row.kind === "category"));
  assert.deepEqual(searchTodoTimelineIndex(index, []), []);
  assert.deepEqual(searchTodoTimelineIndex(index, ["不存在"]), []);
  assert.deepEqual(searchTodoTimelineIndex(index, ["合同"]), first, "filtering never mutates paths");
  const replacement = buildTodoTimelineSearchIndex([{ ...tasks[0], content: "发票", detailText: "新内容" }], "2026-10-14", options);
  assert.equal(searchTodoTimelineIndex(replacement, ["客户"]).length, 0);
  assert.equal(searchTodoTimelineIndex(replacement, ["发票"]).length, first.length);
});
