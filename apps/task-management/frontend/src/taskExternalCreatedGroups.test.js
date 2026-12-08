import assert from "node:assert/strict";
import test from "node:test";
import { groupExternalCreatedTasks, externalAssigneeSourceId, uniqueExternalAssigneeIds } from "./taskExternalCreatedGroups.js";
import { datedTaskLocations } from "./taskNodeLocations.js";
import { personalTaskGroupMoveError } from "./taskPersonalTaskGroups.js";

const date = "2026-11-04";
const task = (id, responsible, children = []) => ({ id: `task:${id}`, sourceId: `task:${id}`,
  nodeId: id, taskId: id, kind: "task", title: id, createdByUserId: "me", assigneeUserId: responsible,
  timelineDate: date, timelineMoveEnabled: true, isReference: true, isOriginal: false, children });
const label = (id, children = []) => ({ id, kind: "category", title: id, timelineDate: date, children });
const tree = (children) => label("root", [{ ...label("fallback", children), timelineDefaultRole: "external-created" }]);
const flatten = (node) => [node, ...(node.children || []).flatMap(flatten)];
const groups = (root) => root.children[0].children.filter((node) => node.timelineAssigneeGroup);
const tasks = (node) => flatten(node).filter((row) => row.kind === "task").map((row) => row.taskId);

test("负责人三个分支互斥命中，按当前负责人更新，不修改位置或引用身份", () => {
  const original = tree([task("mine", "me"), task("empty", ""), task("sent", "other")]);
  const snapshot = structuredClone(original);
  const projected = groupExternalCreatedTasks(original, "me", date);
  assert.deepEqual(groups(projected).map((row) => row.title), ["我负责的", "未分配的", "交办他人的"]);
  assert.deepEqual(groups(projected).map(tasks), [["mine"], ["empty"], ["sent"]]);
  assert.deepEqual(original, snapshot);
  for (const row of flatten(projected).filter((node) => node.kind === "task")) {
    assert.equal(row.nodeId, row.taskId);
    assert.equal(row.isReference, true);
    assert.equal(row.isOriginal, false);
    assert.equal(externalAssigneeSourceId(row.id), `task:${row.taskId}`);
  }
  original.children[0].children[1].assignees = [{ userId: "other" }];
  assert.deepEqual(groups(groupExternalCreatedTasks(original, "me", date)).map(tasks), [["mine"], [], ["empty", "sent"]]);
});

test("只过滤主动任务，携带递归子树和单链父路径，布局不增加关联位置", () => {
  const sent = task("sent", "other", [label("下面的标签")]);
  sent.startDate = "2030-01-01";
  const mine = task("mine", "me", [sent]);
  const original = tree([label("父标签", [mine, task("旁支", ""), label("纯标签")])]);
  const projected = groupExternalCreatedTasks(original, "me", date);
  assert.deepEqual(groups(projected).map(tasks), [["mine", "sent"], ["旁支"], ["mine", "sent"]]);
  assert.equal(flatten(groups(projected)[0]).some((row) => row.title === "下面的标签"), true);
  assert.equal(flatten(groups(projected)[2]).some((row) => row.title === "旁支"), false);
  assert.equal(flatten(projected).some((row) => row.title === "纯标签"), true);
  assert.equal(datedTaskLocations(projected, "mine", date).length, 1);
  assert.equal(new Set(flatten(projected).map((row) => row.id)).size, flatten(projected).length);
  const minePositions = flatten(projected).filter((row) => row.taskId === "mine").map((row) => row.id);
  assert.equal(uniqueExternalAssigneeIds(minePositions).length, 1, "same stored position submits once across groups");
  assert.equal(uniqueExternalAssigneeIds([...minePositions, "task:another-reference:external-assignee-mine"]).length, 2);
});

test("仅识别自动分类角色，固定分支不接受移动，普通同名标签及其他日期不变", () => {
  const original = tree([task("mine", "me")]);
  original.children.push(label("其他视图（我创建的）", [task("ordinary", "me")]));
  const projected = groupExternalCreatedTasks(original, "me", date);
  assert.deepEqual(projected.children[1], original.children[1]);
  assert.deepEqual(groupExternalCreatedTasks(original, "me", "2026-11-05"), original);
  for (const row of groups(projected)) {
    assert.equal(row.canCreateTask, false);
    assert.equal(row.canInlineRename, false);
    assert.match(personalTaskGroupMoveError([], row), /自动归类/);
  }
  assert.equal(personalTaskGroupMoveError([], groups(projected)[0].children[0]), "");
});
