import assert from "node:assert/strict";
import test from "node:test";
import { boardPersonId, outgoingAssigneeOptions, outgoingBoardTree, OUTGOING_BOARD_ID } from "./taskOutgoingBoard.js";
import { buildPersonalTaskSummaries } from "./taskPersonalSummaries.js";
import { personalBoardTasks } from "./taskPersonalBoard.js";
import { createTreeLayout, TREE_LAYOUT } from "./treeLayout.js";

test("assignees rank by distinct unfinished tasks, with completed and terminated excluded", () => {
  const task = (id, assigneeUserId, workflowStage = "processing") => ({ id, assigneeUserId, workflowStage });
  const tasks = [task("1", "a"), task("2", "a", "pending_confirmation"), task("3", "a", "not_started"),
    task("4", "b"), task("5", "b", "completed"), task("6", "b", "terminated"), task("7", "c", "completed"), task("1", "a")];
  const options = outgoingAssigneeOptions(tasks, "2026-11-13", [{ id: "a", name: "张三", pinyin: "zhangsan", pinyinInitials: "zs" },
    { id: "b", name: "李四" }, { id: "c", name: "王五" }]);
  assert.deepEqual(options.map(option => [option.value, option.count]), [["a", 3], ["b", 1], ["c", 0]]);
  assert.equal(options[0].pinyinInitials, "zs");
  assert.equal(options[0].description, "3项未结束");
  assert.deepEqual(outgoingAssigneeOptions([], "2026-11-13"), []);
});

test("an embedded board replaces only rendered assignee branches and retains task identities", () => {
  const { outgoing } = buildPersonalTaskSummaries({ userId: "me", today: "2026-11-13", tasks: [
    { id: "1", content: "交办", createdByUserId: "me", assigneeUserId: "other", workflowStage: "processing" },
  ] });
  const root = { id: "calendar", kind: "map", children: [outgoing] };
  const before = JSON.stringify(root), projected = outgoingBoardTree(root);
  const layout = createTreeLayout(projected);
  assert.deepEqual(layout.nodes.map(node => node.id), ["calendar", OUTGOING_BOARD_ID]);
  const board = layout.nodes.at(-1);
  assert.equal(board.width, TREE_LAYOUT.outgoingBoardWidth);
  assert.equal(board.height, TREE_LAYOUT.outgoingBoardHeight);
  assert.deepEqual(personalBoardTasks(projected), personalBoardTasks(root));
  assert.equal(JSON.stringify(root), before);
  assert.equal(outgoingBoardTree({ id: "ordinary", children: [] }).id, "ordinary");
});

test("cycle filtering counts distinct open work and retains people with no matches", () => {
  const tasks = [
    { id: "1", assigneeUserId: "a", planningHorizon: "long", workflowStage: "processing" },
    { id: "1", assigneeUserId: "a", planningHorizon: "long", workflowStage: "processing" },
    { id: "2", assigneeUserId: "b", taskLabels: ["长期"], workflowStage: "processing" },
    { id: "3", assigneeUserId: "b", planningHorizon: "long", workflowStage: "completed" },
  ];
  const counts = horizon => outgoingAssigneeOptions(tasks, "2026-11-13", [], horizon)
    .map(person => [person.value, person.count]);
  assert.deepEqual(counts("long"), [["a", 1], ["b", 0]]);
  assert.deepEqual(counts("short"), [["b", 1], ["a", 0]]);
  assert.deepEqual(counts("all"), [["a", 1], ["b", 1]]);
});

test("daily reminders group incoming work by creator and count unread closed work as reminders", () => {
  const rows = [
    { id: "1", taskId: "10", createdByUserId: "a", assigneeUserId: "me", workflowStage: "completed" },
    { id: "2", taskId: "11", createdByUserId: "a", assigneeUserId: "me", workflowStage: "processing" },
    { id: "3", taskId: "12", createdByUserId: "b", assigneeUserId: "me", workflowStage: "terminated", createdByName: "乙" },
  ];
  assert.equal(boardPersonId(rows[0], true), "a");
  assert.equal(boardPersonId(rows[0]), "me");
  const options = outgoingAssigneeOptions([...rows, rows[0]], "2026-11-16",
    [{ id: "a", name: "甲", pinyin: "jia", pinyinInitials: "j" }], "all", { incoming: true, reminders: true });
  assert.deepEqual(options.map(row => [row.value, row.label, row.count, row.description]),
    [["a", "甲", 2, "2项提醒"], ["b", "乙", 1, "1项提醒"]]);
  assert.equal(options[0].pinyinInitials, "j");
});
