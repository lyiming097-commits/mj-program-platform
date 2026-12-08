import assert from "node:assert/strict";
import test from "node:test";
import { buildPersonalTaskSummaries } from "./taskPersonalSummaries.js";

const today = "2026-11-12";
const task = (id, extra = {}) => ({ id, content: id, isTask: true, createdByUserId: "me",
  assigneeUserId: "other", assigneeUserName: "张三", workflowStage: "processing", ...extra });
const state = (categories, taskPlacements = []) => ({ sharedTree: true,
  effectiveDate: "0001-01-01", categories, taskPlacements });
const children = node => [node, ...node.children.flatMap(children)];
const ids = root => children(root).filter(node => node.kind === "task").map(node => node.taskId);
const summarize = values => buildPersonalTaskSummaries({ userId: "me", today, ...values });

test("outgoing includes only own creations assigned to another person across authorized sources", () => {
  const tasks = [task("company", { sourceScope: "company" }), task("department", { sourceScope: "department" }),
    task("personal", { sourceScope: "person" }), task("same-name", { assigneeUserId: "other2" }),
    task("empty", { assigneeUserId: "" }), task("self", { assigneeUserId: "me" }),
    task("received", { createdByUserId: "other", assigneeUserId: "me" }),
    task("not-my-creation", { createdByUserId: "someone", assigneeUserId: "other" }),
    task("redacted", { canViewDetails: false }), task("deleted", { isDeleted: true })];
  const before = JSON.stringify(tasks);
  const { outgoing, placements } = summarize({ tasks });
  assert.equal(outgoing.summaryCount, 4);
  assert.deepEqual(outgoing.children.map(node => [node.title, node.summaryCount]), [["张三", 3], ["张三", 1]]);
  assert.deepEqual(new Set(ids(outgoing)), new Set(["company", "department", "personal", "same-name"]));
  assert.equal(new Set(children(outgoing).map(node => node.id)).size, children(outgoing).length);
  assert.ok(placements.every(node => !node.canMoveNode && !node.canDeleteTask && !node.isReference));
  assert.equal(JSON.stringify(tasks), before);
});

test("outgoing is independent of calendar, collection and memo positions", () => {
  const tasks = [task("a"), task("b", { createdByUserId: "someone", assigneeUserId: "someone" })];
  const shared = state([{ id: "label", name: "父路径", defaultRole: "memo" }, { id: "sibling", name: "不携带兄弟", parentId: "label" },
    { id: "a", name: "A", contentTaskId: "a", displayType: "task", parentId: "label" },
    { id: "child", name: "携带标签", parentId: "a" }], [{ taskId: "b", categoryId: "a" }]);
  const { outgoing } = summarize({ tasks, collectionVersions: [shared],
    dailyVersions: [{ ...shared, sharedTree: false, dailyArrangement: true, effectiveDate: "2026-10-01" }] });
  assert.deepEqual(outgoing, summarize({ tasks }).outgoing);
  assert.deepEqual(ids(outgoing), ["a"]);
  assert.equal(outgoing.summaryCount, 1);
  assert.equal(outgoing.children[0].children[0].children.length, 0);
});

test("completed plan tasks never populate the independent manual archive or its placements", () => {
  const done = { workflowStage: "completed", timelineEndDate: "2026-11-10" };
  const tasks = [task("old", done), task("today", { ...done, timelineEndDate: today }),
    task("terminated", { ...done, workflowStage: "terminated" }), task("open"),
    task("memo", done), task("mixed-done", done), task("undated", { workflowStage: "completed" }),
    task("personal", { ...done, assigneeUserId: "me" })];
  const shared = state([{ id: "pure", name: "纯标签" }, { id: "mixed", name: "有未完成下级" },
    { id: "memo", name: "备忘录", defaultRole: "memo" }], [
    { taskId: "today" }, { taskId: "open", categoryId: "mixed" }, { taskId: "mixed-done", categoryId: "mixed" },
    { taskId: "memo", categoryId: "memo" }, { taskId: "undated" }, { taskId: "personal" }]);
  const day = date => ({ effectiveDate: date, dailyArrangement: true,
    categories: [{ id: "branch", name: "旧月份分支" }], taskPlacements: [
      { taskId: "old", categoryId: "branch" }, { taskId: "terminated", parentTaskId: "old" }] });
  const { archived, outgoing, placements } = summarize({ tasks, collectionVersions: [shared],
    dailyVersions: [day("2026-10-01"), day("2026-10-02")] });
  assert.equal(archived.id, "todo-timeline:archived");
  assert.equal(archived.title, "任务归档");
  assert.equal(archived.fixedRoot, true);
  assert.equal(archived.summaryCount, 0);
  assert.deepEqual(archived.children, []);
  assert.deepEqual(placements.map(node => node.taskId), ids(outgoing));
  assert.ok(!placements.some(node => node.taskId === "personal"));
  assert.deepEqual(archived, summarize({ tasks: [], today: "2026-11-13" }).archived);
});

test("supervised summaries use the viewed owner and cannot acquire edit permissions", () => {
  const { outgoing, placements } = buildPersonalTaskSummaries({ userId: "other", today, readOnly: true,
    tasks: [task("mine"), task("theirs", { createdByUserId: "other", assigneeUserId: "me", canEditTask: true })] });
  assert.deepEqual(ids(outgoing), ["theirs"]);
  assert.ok(placements.every(node => node.canEditTask === false && node.canProcessTask === false));
});

test("parent and child assigned to different people appear only under their own assignee", () => {
  const tasks = [task("a"), task("b", { assigneeUserId: "other2", assigneeUserName: "李四" }), task("sibling")];
  const shared = state([], [{ taskId: "a" }, { taskId: "b", parentTaskId: "a" }, { taskId: "sibling", parentTaskId: "a" }]);
  const { outgoing } = summarize({ tasks, collectionVersions: [shared] });
  const groups = new Map(outgoing.children.map(node => [node.title, node]));
  assert.deepEqual(ids(groups.get("张三")), ["a", "sibling"]);
  assert.deepEqual(ids(groups.get("李四")), ["b"]);
  assert.ok(outgoing.children.every(group => group.children.every(node => node.children.length === 0)));
  const rows = children(outgoing);
  assert.equal(new Set(rows.map(node => node.id)).size, rows.length);
  assert.equal(new Set(rows.map(node => node.nodeId)).size, rows.length);
});

test("changing dates and layouts does not change outgoing tasks or their stable node identities", () => {
  const tasks = [task("shared"), task("dated"), task("child", { createdByUserId: "someone" })];
  const shared = state([{ id: "shared-path", name: "共享路径" }], [{ taskId: "shared", categoryId: "shared-path" }]);
  const date = (effectiveDate, name) => ({ effectiveDate, dailyArrangement: true,
    categories: [{ id: "date-path", name }, { id: "unrelated", name: "不应携带" }],
    taskPlacements: [{ taskId: "shared", categoryId: "date-path" }, { taskId: "dated", categoryId: "date-path" },
      { taskId: "child", parentTaskId: "dated" }] });
  const { outgoing } = summarize({ tasks, collectionVersions: [shared],
    dailyVersions: [date("2026-11-09", "旧位置"), date("2026-11-11", "最新位置")] });
  assert.deepEqual(ids(outgoing), ["shared", "dated"]);
  assert.deepEqual(outgoing, summarize({ tasks, dailyVersions: [date("2026-12-01", "重新规划")] }).outgoing);
  assert.deepEqual(outgoing, summarize({ tasks }).outgoing);
});

test("many assignees receive flat task groups without losing or duplicating task records", () => {
  const tasks = Array.from({ length: 1200 }, (_, index) => task(String(index), { assigneeUserId: `person-${index % 300}` }));
  const shared = state([], tasks.map(item => ({ taskId: item.id })));
  const { outgoing } = summarize({ tasks: [...tasks, ...tasks], collectionVersions: [shared] });
  assert.equal(outgoing.children.length, 300);
  assert.equal(outgoing.summaryCount, 1200);
  assert.ok(outgoing.children.every(node => ids(node).length === 4));
  assert.equal(new Set(ids(outgoing)).size, 1200);
});
