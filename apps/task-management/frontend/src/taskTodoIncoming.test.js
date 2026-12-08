import assert from "node:assert/strict";
import test from "node:test";
import { buildTaskTodoTimelineProjection } from "./taskTodoTimelineProjection.js";
import { taskBelongsToPersonalWork, taskIncomingSource } from "./taskTodoIncoming.js";
import { searchTodoTimeline } from "./taskTodoTimelineSearch.js";
import { projectedDatedTaskLocations } from "./taskNodeLocations.js";

const day = "2026-10-10";
const task = (id, extra = {}) => ({ id, content: id, startDate: day, workflowState: "processing",
  originScope: "person", originUserId: "someone", originUserName: "张三", ...extra });
function build(tasks, placements = [], categories = [], extra = {}) {
  const projection = buildTaskTodoTimelineProjection(tasks, day, { currentUserId: "me", versions: [{
    effectiveDate: "0001-01-01", categories, taskPlacements: placements,
  }], ...extra });
  const date = projection.years.find((year) => year.year === 2026).months.find((month) => month.key === "2026-10")
    .weeks.flatMap((week) => week.days).find((date) => date.date === day);
  return { projection, date, inbox: date.categories.find((category) => category.incomingRoot) };
}

test("daily log separates own work from company, department and sender groups", () => {
  const { projection, date, inbox } = build([
    task("mine", { originUserId: "me", personalWorkOwnerId: "me" }), task("person1"), task("person2"),
    task("dept", { originScope: "department", originDepartmentId: "8", originDepartmentName: "产品部" }),
    task("company", { originScope: "company" }),
  ]);
  assert.equal(inbox.name, "他人交办我的");
  assert.deepEqual(date.rootEntries.map((row) => row.id), ["mine"]);
  assert.deepEqual(inbox.children.map((group) => [group.name, group.entries.map((row) => row.id)]), [
    ["公司", ["company"]], ["产品部", ["dept"]], ["张三", ["person1", "person2"]],
  ]);
  assert.equal(inbox.taskCount, 4);
  assert.equal(date.taskCount, 5);
  assert.equal(projection.taskCount, 5);
  assert.equal(new Set(projection.taskInstances.map((row) => row.instanceId || row.id)).size, 5);
});

test("My Tasks can exclude automatic incoming branches while keeping arranged tasks", () => {
  const tasks = [task("mine", { personalWorkOwnerId: "me" }), task("arranged"), task("incoming-only")];
  const options = { currentUserId: "me", includeIncoming: false, versions: [{
    effectiveDate: "0001-01-01", sharedTree: true,
    categories: [{ id: "label", name: "他人交办我的", startDate: day }],
    taskPlacements: [{ taskId: "arranged", categoryId: "label" }],
  }] };
  const projection = buildTaskTodoTimelineProjection(tasks, day, options);
  const date = projection.years.flatMap((year) => year.months).find((month) => month.key === "2026-10")
    .weeks.flatMap((week) => week.days).find((row) => row.date === day);
  assert.equal(date.categories.some((category) => category.incomingRoot), false);
  assert.equal(date.categories[0].name, "他人交办我的", "user labels are not removed by title");
  assert.equal(date.categories[0].entries[0].id, "arranged");
  assert.deepEqual(date.rootEntries.map((entry) => entry.id), ["mine"]);
  assert.equal(date.taskCount, 2);
  assert.deepEqual(projectedDatedTaskLocations(projection, "incoming-only", day), []);
  assert.equal(projectedDatedTaskLocations(projection, "arranged", day).length, 1);
  assert.deepEqual(searchTodoTimeline(tasks, day, options, ["incoming-only"]), []);
  assert.ok(searchTodoTimeline(tasks, day, options, ["arranged"]).length);
  const complete = buildTaskTodoTimelineProjection(tasks, day, { ...options, includeIncoming: true, fullTree: true });
  const inbox = complete.years.flatMap((year) => year.months).find((month) => month.key === "2026-10")
    .weeks.flatMap((week) => week.days).find((row) => row.date === day).categories.find((row) => row.incomingRoot);
  assert.deepEqual(inbox.children.flatMap((group) => group.entries.map((entry) => entry.id)).sort(), ["arranged", "incoming-only"]);
});

test("organized assignments keep a shared inbox reference but own tasks never do", () => {
  const external = task("external"), mine = task("mine", { originUserId: "me", personalWorkOwnerId: "me" });
  const { date, inbox } = build([external, mine], [
    { taskId: "external", categoryId: "1" },
    { taskId: "mine", categoryId: "1", retainInOther: true },
  ], [{ id: "1", name: "今天要做" }]);
  assert.deepEqual(date.categories[0].entries.map((row) => row.id), ["external", "mine"]);
  assert.deepEqual(inbox.children[0].entries.map((row) => row.id), ["external"]);
  assert.equal(inbox.children[0].entries[0].instanceId, "external:other:external");
  assert.equal(inbox.children[0].entries[0].task, external);
  external.content = "同步更名";
  assert.equal(date.categories[0].entries[0].task.content, "同步更名");
  assert.equal(inbox.children[0].entries[0].task.content, "同步更名");
});

test("an incoming task can be placed directly in the log and keep its sender entry", () => {
  const { date, inbox } = build([task("external")], [{ taskId: "external", inDay: true }]);
  assert.deepEqual(date.rootEntries.map((row) => row.id), ["external"]);
  assert.equal(inbox.children[0].entries[0].instanceId, "external:other:external");
});

test("finishing today retains both log and department entries until tomorrow, with history preserved", () => {
  const external = task("external", { originScope: "department", originDepartmentId: "8", originDepartmentName: "产品部" });
  const mine = task("mine", { originUserId: "me", personalWorkOwnerId: "me" });
  const placements = [{ taskId: "external", inDay: true }, { taskId: "mine", inDay: true }];
  assert.equal(build([external, mine], placements).inbox.taskCount, 1);
  for (const item of [external, mine]) Object.assign(item, { workflowState: "completed", timelineEndDate: day });
  const { date, inbox } = build([external, mine], placements);
  assert.deepEqual(date.rootEntries.map((entry) => entry.id), ["external", "mine"]);
  assert.equal(inbox.children[0].name, "产品部");
  assert.equal(inbox.children[0].entries[0].task, external);
  assert.equal(inbox.children[0].entries[0].instanceId, "external:other:external");
  assert.equal(date.taskCount, 2, "shared entries do not double count a completed task");
  const next = buildTaskTodoTimelineProjection([external, mine], "2026-10-11", {
    currentUserId: "me", retainHistory: true, activeMonth: "2026-10",
    versions: [{ effectiveDate: "0001-01-01", categories: [], taskPlacements: placements }],
  });
  const dates = next.years[0].months[9].weeks.flatMap((week) => week.days);
  assert.equal(dates.find((date) => date.date === "2026-10-11").taskCount, 0);
  const history = dates.find((date) => date.date === day);
  assert.equal(history.rootEntries.length, 2);
  assert.equal(history.categories.find((category) => category.incomingRoot).children[0].entries[0].task, external);
});

test("mixed personal hierarchy stays in the log while inbox tasks group independently by source", () => {
  const { date, inbox } = build([
    task("parent"), task("mine", { originUserId: "me", personalWorkOwnerId: "me" }),
    task("department", { originScope: "department", originDepartmentId: "8", originDepartmentName: "产品部" }),
  ], [{ taskId: "mine", parentTaskId: "parent" }, { taskId: "department", categoryId: "1" }],
  [{ id: "1", name: "任务下标签", parentTaskId: "parent" }, { id: "2", name: "旧其他下标签", parentOther: true }]);
  assert.equal(date.rootEntries[0].id, "parent");
  assert.equal(date.rootEntries[0].entries[0].id, "mine");
  assert.equal(date.rootEntries[0].categories[0].entries[0].id, "department");
  assert.ok(date.categories.some((category) => category.id === "2"));
  assert.deepEqual(inbox.children.map((group) => group.entries.map((row) => row.id)), [["department"], ["parent"]]);
  assert.ok(inbox.children.every((group) => group.entries.every((row) => !row.entries.length && !row.categories.length)));
});

test("same named sources stay separate and assignment changes do not change provenance", () => {
  const a = task("a", { originUserId: "one" }), b = task("b", { originUserId: "two" });
  const { inbox } = build([a, b]);
  assert.equal(inbox.children.length, 2);
  assert.notEqual(inbox.children[0].id, inbox.children[1].id);
  a.assigneeUserId = "changed";
  assert.deepEqual(taskIncomingSource(a, "me"), { key: "person:one", name: "张三", type: "person" });
  assert.deepEqual(taskIncomingSource(a, "one"), { key: "person:one", name: "张三", type: "person" });
});

test("source groups follow dated visibility and do not invent tasks on empty dates", () => {
  const { date, inbox, projection } = build([
    task("future", { startDate: "2026-10-12" }),
    task("done", { startDate: "2026-10-08", workflowState: "completed", timelineEndDate: "2026-10-09" }),
  ]);
  assert.equal(date.taskCount, 0);
  assert.equal(inbox, undefined, "empty dates do not display an empty incoming wrapper");
  const future = projection.years[0].months[9].weeks.flatMap((week) => week.days).find((date) => date.date === "2026-10-12");
  assert.equal(future.categories.find((category) => category.incomingRoot).children[0].entries[0].id, "future");
});

test("incoming dates share local work's active rules, search and deduplicated locations", () => {
  const pairs = [
    ["undated", { startDate: null }],
    ["estimate-only", { startDate: null, estimatedCompletionDate: "2026-10-12" }],
    ["future", { startDate: "2026-10-12", estimatedCompletionDate: "2026-10-14" }],
    ["done", { startDate: "2026-10-07", estimatedCompletionDate: "2026-10-08", workflowState: "completed", timelineEndDate: day }],
    ["terminated", { startDate: null, workflowState: "terminated", timelineEndDate: "2026-10-09" }],
  ];
  const tasks = pairs.flatMap(([id, extra]) => [task(`local-${id}`, { ...extra, personalWorkOwnerId: "me" }),
    task(`incoming-${id}`, { ...extra, originScope: "company" })]);
  const options = { currentUserId: "me", includeIncoming: true, activeMonth: "2026-10", versions: [{
    effectiveDate: "0001-01-01", sharedTree: true,
    categories: [{ id: "arranged", name: "整理位置" }],
    taskPlacements: [{ taskId: "incoming-done", categoryId: "arranged" }],
  }] };
  const projection = buildTaskTodoTimelineProjection(tasks, day, options);
  const dates = projection.years.flatMap((year) => year.months).find((month) => month.key === "2026-10")
    .weeks.flatMap((week) => week.days);
  for (const date of dates) for (const [id] of pairs) {
    assert.equal(date.visibleTaskIds.includes(`incoming-${id}`), date.visibleTaskIds.includes(`local-${id}`), `${date.date}: ${id}`);
  }
  const current = dates.find((date) => date.date === day);
  assert.equal(current.taskCount, 6, "arranged and automatic occurrences count once per task");
  assert.deepEqual(new Set(current.visibleTaskIds), new Set(["local-undated", "incoming-undated", "local-estimate-only",
    "incoming-estimate-only", "local-done", "incoming-done"]));
  assert.equal(projectedDatedTaskLocations(projection, "incoming-undated", day).length, 1);
  assert.equal(projectedDatedTaskLocations(projection, "incoming-done", day).length, 2);
  assert.ok(searchTodoTimeline(tasks, day, options, ["incoming-undated"])
    .some((result) => result.nodeId.includes(`:${day}:incoming-undated`)));
  assert.equal(dates.find((date) => date.date === "2026-10-11").taskCount, 0);
  assert.equal(dates.find((date) => date.date === "2026-10-13").taskCount, 2);
});

test("the dedicated incoming entry retains its root even when empty", () => {
  const { inbox } = build([], [], [], { fullTree: true });
  assert.equal(inbox.name, "他人交办我的");
  assert.equal(inbox.taskCount, 0);
});

test("master membership uses creator or assignee while legacy incoming groups keep source provenance", () => {
  const local = task("local", { createdByUserId: "me", personalWorkOwnerId: "me", assigneeUserId: "someone" });
  const custom = task("custom", { originUserId: "me", originUserName: "自己", assigneeUserId: "me" });
  const foreignPersonal = task("foreign", { personalWorkOwnerId: "someone", assigneeUserId: "me" });
  const unassigned = task("unassigned", { createdByUserId: "me", originUserId: "me", treeScope: "person", treeUserId: "me" });
  const visible = [local, custom, foreignPersonal, unassigned].filter((row) => taskBelongsToPersonalWork(row, "me"));
  assert.deepEqual(visible.map((row) => row.id), ["local", "custom", "foreign", "unassigned"]);
  const { date, inbox } = build(visible);
  assert.deepEqual(date.rootEntries.map((row) => row.id), ["local"]);
  assert.deepEqual(new Set(inbox.children.flatMap((group) => group.entries.map((row) => row.id))), new Set(["custom", "foreign", "unassigned"]));
  for (const row of visible) row.assigneeUserId = "other";
  assert.deepEqual(visible.filter((row) => taskBelongsToPersonalWork(row, "me")).map((row) => row.id), ["local", "unassigned"]);
});

test("current assignee list is authoritative and redacted, deleted and plain labels stay excluded", () => {
  const shared = task("shared", { assigneeUserId: "me", assignees: [{ userId: "other" }] });
  assert.equal(taskBelongsToPersonalWork(shared, "me"), false);
  assert.equal(taskBelongsToPersonalWork(shared, "other"), true);
  for (const flag of [{ isDeleted: true }, { isTask: false }, { detailsRedacted: true }, { isProjectionContext: true }]) {
    assert.equal(taskBelongsToPersonalWork({ ...shared, personalWorkOwnerId: "me", ...flag }, "me"), false);
  }
  assert.equal(taskBelongsToPersonalWork(shared, ""), false);
});
