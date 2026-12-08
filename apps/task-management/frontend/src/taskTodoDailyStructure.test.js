import assert from "node:assert/strict";
import test from "node:test";
import { createDailyStructureSelector } from "./taskTodoDailyStructure.js";
import { buildTaskTodoTimelineProjection, applyTodoTimelineMutation, todoTimelineStateForDate } from "./taskTodoTimelineProjection.js";

const task = (id, extra = {}) => ({ id, content: `任务${id}`, personalWorkOwnerId: "me", originScope: "person",
  workflowStage: "processing", startDate: "2026-10-12", estimatedCompletionDate: "2026-10-12", ...extra });
const version = (effectiveDate, categories, taskPlacements = []) => ({ effectiveDate,
  categories: categories.map((row) => ({ name: `任务${row.contentTaskId || row.id}`, ...row })), taskPlacements,
  taskCategories: [], dateOnly: true, version: 1 });
const findDay = (projection, date) => projection.years.flatMap((year) => year.months).find((month) => month.key === "2026-10")
  .weeks.flatMap((week) => week.days).find((day) => day.date === date);
const build = (tasks, versions, today = "2026-10-13") => buildTaskTodoTimelineProjection(tasks, today,
  { currentUserId: "me", activeMonth: "2026-10", versions });
const nodes = (day) => {
  const result = [];
  const visit = (row) => {
    result.push(row);
    [...(row.children || row.categories || []), ...(row.entries || [])].forEach(visit);
  };
  [...day.categories, ...day.rootEntries].forEach(visit);
  return result;
};

test("manual collection never synthesizes unarranged external tasks, but keeps explicit references", () => {
  const today = "2026-10-13";
  const tasks = [task("unassigned", { assigneeUserId: "" }),
    task("delegated", { assigneeUserId: "other" }), task("received"),
    task("manual", { assigneeUserId: "other" })];
  const shared = { effectiveDate: "0001-01-01", sharedTree: true,
    categories: [{ id: "memo", name: "备忘录", defaultRole: "memo" },
      { id: "note", name: "手工笔记", parentId: "memo" },
      { id: "explicit", name: "手工引用", parentId: "note", contentTaskId: "manual", displayType: "task", isOriginal: false }],
    taskPlacements: [], taskCategories: [] };
  const projection = buildTaskTodoTimelineProjection(tasks, today, { versions: [shared],
    fullTree: true, fullTreeDate: today, calendarRange: { start: today, end: today } });
  const day = findDay(projection, today);
  const rows = nodes(day);
  assert.deepEqual(rows.map((row) => row.taskEntry || row).filter((row) => row.task).map((row) => row.id), ["manual"]);
  assert.ok(rows.some((row) => row.name === "手工笔记"));
  assert.equal(day.taskCount, 1);
});

test("shared indexing keeps each date's seeds and paths independent without pulling ancestor siblings", () => {
  const state = { sharedTree: true, categories: [
    { id: 'root' },
    { id: 'p', parentId: 'root', contentTaskId: 'p', displayType: 'task', isOriginal: true },
    { id: 'c', parentId: 'p', contentTaskId: 'c', displayType: 'task' },
    { id: 's', parentId: 'p', contentTaskId: 's', displayType: 'task' },
    { id: 'note', startDate: '2026-11-06' },
  ], placements: new Map(['p', 'c', 's'].map(id => [id, { hidden: true }])) };
  const sources = ['p', 'c', 's'].map(id => ({ id, task: { id } }));
  const select = createDailyStructureSelector(state, sources);
  const first = select(new Set(['c']), { day: '2026-11-05' });
  assert.deepEqual([...first.nodes].sort(), ['c:c', 'c:p', 'c:root']);
  assert.deepEqual([...select(new Set(['p']), { day: '2026-11-06' }).nodes].sort(),
    ['c:c', 'c:note', 'c:p', 'c:root', 'c:s']);
  assert.deepEqual([...select(new Set(), { day: '2026-11-06' }).nodes], ['c:note']);
  assert.deepEqual([...select(new Set(), { day: '2026-11-07' }).nodes], []);
  assert.deepEqual([...first.nodes].sort(), ['c:c', 'c:p', 'c:root'], 'later dates cannot mutate earlier selection');
  const changed = { ...state, categories: state.categories.map(row => row.id === 'c' ? { ...row, parentId: '' } : row) };
  const newTree = createDailyStructureSelector(changed, sources);
  assert.deepEqual([...newTree(new Set(['c'])).nodes], ['c:c'], 'saved relationship changes get a fresh index');
});

test("exact daily snapshots never leak labels into unarranged future dates or across edits", () => {
  const versions = [version("2026-10-12", [{ id: "1", name: "周一" }]),
    version("2026-10-14", [{ id: "2", name: "周三" }])];
  const projection = build([], versions);
  assert.equal(nodes(findDay(projection, "2026-10-12")).some((row) => row.name === "周一"), true);
  assert.equal(nodes(findDay(projection, "2026-10-13")).some((row) => row.id === "1"), false);
  assert.equal(nodes(findDay(projection, "2026-10-15")).some((row) => row.id === "2"), false);
  const changed = applyTodoTimelineMutation({ versions }, { timelineVersion:
    version("2026-10-12", [{ id: "1", name: "旧日修改" }]) }, "2026-10-13");
  assert.deepEqual(changed.todoCategories, []);
  assert.equal(todoTimelineStateForDate({ versions: changed.todoTimelineVersions }, "2026-10-14").categories[0].name, "周三");
});

test("unfinished child keeps completed ancestors and its descendants without unrelated siblings", () => {
  const tasks = [task("p", { workflowStage: "completed", timelineEndDate: "2026-10-12" }), task("c"),
    task("s", { workflowStage: "completed", timelineEndDate: "2026-10-12" }),
    task("u", { startDate: "", estimatedCompletionDate: "" })];
  const categories = [
    { id: "1", name: "路径", rolledFromDate: "2026-10-12" },
    { id: "2", parentId: "1", contentTaskId: "p", displayType: "task", isOriginal: true },
    { id: "3", parentId: "2", contentTaskId: "c", displayType: "task", isOriginal: true },
    { id: "4", parentId: "3", name: "跟随备注", rolledFromDate: "2026-10-12" },
    { id: "5", parentId: "2", contentTaskId: "s", displayType: "task" },
    { id: "6", parentId: "3", contentTaskId: "u", displayType: "task" },
  ];
  const projection = build(tasks, [version("2026-10-13", categories, tasks.map(({ id }) => ({ taskId: id, hidden: true })))]);
  const day = findDay(projection, "2026-10-13");
  const all = nodes(day);
  assert.deepEqual(all.filter((row) => row.taskEntry).map((row) => row.taskEntry.id), ["p", "c", "u"]);
  assert.equal(all.find((row) => row.id === "3").parentId, "2");
  assert.equal(all.some((row) => row.name === "跟随备注"), true);
  assert.equal(all.some((row) => row.id === "5"), false);
  assert.equal(day.taskCount, 3);
});

test("primary rollover demotes existing position, keeps all references and planned history", () => {
  const local = task("a");
  const versions = [version("2026-10-12", [{ id: "1", name: "旧日标签" }], [{ taskId: "a", categoryId: "1" }]),
    version("2026-10-13", [
      { id: "2", contentTaskId: "a", displayType: "task", isOriginal: false },
      { id: "3", contentTaskId: "a", displayType: "task", isOriginal: true, rolledFromDate: "2026-10-12" },
      { id: "4", contentTaskId: "a", displayType: "task", isOriginal: false, rolledFromDate: "2026-10-12" },
    ], [{ taskId: "a", inDay: true }])];
  const projection = build([local], versions);
  const rows = nodes(findDay(projection, "2026-10-13")).map((row) => row.taskEntry || row).filter((row) => row.task);
  assert.equal(rows.length, 4);
  assert.equal(rows.filter((row) => row.isOriginal).length, 1);
  assert.equal(rows.find((row) => row.isOriginal).timelineNodeId, "3");
  assert.equal(rows.every((row) => row.task === local), true);
  assert.equal(findDay(projection, "2026-10-12").taskCount, 1);
  const finished = build([{ ...local, workflowStage: "completed", timelineEndDate: "2026-10-13" }], versions, "2026-10-15");
  assert.equal(findDay(finished, "2026-10-13").taskCount, 1);
  assert.equal(findDay(finished, "2026-10-15").taskCount, 0);
});

test("rolled labels follow visible tasks only while original labels remain on their own day", () => {
  const versions = [version("2026-10-13", [
    { id: "1", name: "旧日手写" },
    { id: "2", name: "顺延标签", rolledFromDate: "2026-10-12" },
    { id: "3", parentId: "2", contentTaskId: "a", displayType: "task", isOriginal: true },
    { id: "4", parentId: "3", name: "跟随备注", rolledFromDate: "2026-10-12" },
  ], [{ taskId: "a", hidden: true }])];
  const projection = build([task("a")], versions, "2026-10-14");
  const past = nodes(findDay(projection, "2026-10-13"));
  assert.equal(past.some((row) => row.id === "1"), true);
  assert.equal(past.some((row) => ["2", "3", "4"].includes(row.id)), false);
  assert.equal(findDay(projection, "2026-10-14").taskCount, 1);
});

test("saved branches cannot pull a later-starting task into yesterday as an ancestor or descendant", () => {
  const tasks = [task("p"), task("future", { startDate: "2026-10-14", estimatedCompletionDate: "" }), task("c")];
  const categories = [
    { id: "1", contentTaskId: "p", displayType: "task" },
    { id: "2", parentId: "1", contentTaskId: "future", displayType: "task" },
    { id: "3", parentId: "2", contentTaskId: "c", displayType: "task" },
    { id: "4", contentTaskId: "future", displayType: "task" },
  ];
  const versions = [version("2026-10-13", categories, tasks.map(({ id }) => ({ taskId: id, hidden: true })))];
  const projection = build(tasks, versions);
  const day = findDay(projection, "2026-10-13");
  assert.deepEqual(nodes(day).filter((row) => row.taskEntry).map((row) => row.taskEntry.id), ["p", "c"]);
  assert.equal(day.taskCount, 2);
  assert.equal(projection.taskInstances.some((row) => row.effectiveDate < "2026-10-14" && row.id === "future"), false);
  assert.equal(nodes(findDay(projection, "2026-10-14")).some((row) => row.task?.id === "future"), true);
  assert.equal(versions[0].categories.length, 4, "stored daily structure is left intact");
});

test("active occurrences bypass passive date gates without allowing future passive descendants", () => {
  for (const active of [
    { startDate: "", estimatedCompletionDate: "2026-10-16" },
    { startDate: "", estimatedCompletionDate: "" },
    { startDate: "2026-10-16", workflowStage: "completed", timelineEndDate: "2026-10-13" },
    { startDate: "2026-10-16", workflowStage: "terminated", timelineEndDate: "2026-10-13" },
  ]) {
    const tasks = [task("active", active), task("future", { startDate: "2026-10-16", estimatedCompletionDate: "" })];
    const projection = build(tasks, [version("2026-10-13", [
      { id: "1", name: "当日安排" },
      { id: "2", parentId: "1", contentTaskId: "active", displayType: "task" },
      { id: "3", parentId: "2", contentTaskId: "future", displayType: "task" },
    ], tasks.map(({ id }) => ({ taskId: id, hidden: true })))]);
    const day = findDay(projection, "2026-10-13");
    assert.deepEqual(nodes(day).filter((row) => row.taskEntry).map((row) => row.taskEntry.id), ["active"]);
  }
});

test("legacy dated snapshots carry eligible descendants without horizon filtering", () => {
  const parent = task("parent", { startDate: "2026-10-13", estimatedCompletionDate: "2026-10-13" });
  const long = task("long", { planningHorizon: "long", createdAt: "2026-10-01T08:00:00Z",
    planningHorizonChangedAt: "2026-10-10T08:00:00Z", estimatedCompletionDate: "2026-11-01" });
  const child = task("child", { startDate: "2026-10-13", estimatedCompletionDate: "2026-10-13" });
  const categories = [
    { id: "1", contentTaskId: "parent", displayType: "task" },
    { id: "2", parentId: "1", contentTaskId: "long", displayType: "task" },
    { id: "3", parentId: "2", contentTaskId: "child", displayType: "task" },
  ];
  const versions = [version("2026-10-13", categories,
    [parent, long, child].map(({ id }) => ({ taskId: id, hidden: true })))];
  const withoutChild = build([parent, long, { ...child, startDate: "2026-10-14",
    estimatedCompletionDate: "2026-10-14" }], versions);
  assert.deepEqual(nodes(findDay(withoutChild, "2026-10-13"))
    .filter((row) => row.taskEntry).map((row) => row.taskEntry.id), ["parent", "long"]);
  const withChild = build([parent, long, child], versions);
  assert.deepEqual(nodes(findDay(withChild, "2026-10-13"))
    .filter((row) => row.taskEntry).map((row) => row.taskEntry.id), ["parent", "long", "child"]);
});

test("converted dated labels keep existing completed branches without reviving inactive occurrences", () => {
  const tasks = [task("b", { workflowStage: "completed", timelineEndDate: "2026-10-12" }), task("d")];
  const versions = [version("2026-10-13", [
    { id: "a", name: "A独立标签", keepVisible: true, keepSubtree: true, rolledFromDate: "2026-10-12" },
    { id: "b", parentId: "a", contentTaskId: "b", displayType: "task" },
    { id: "d", parentId: "a", contentTaskId: "d", displayType: "task" },
    { id: "hidden", name: "原本不可见的位置", keepVisible: false, keepSubtree: false },
  ], tasks.map(({ id }) => ({ taskId: id, hidden: true })))];
  const rows = nodes(findDay(build(tasks, versions), "2026-10-13"));
  assert.equal(rows.find((row) => row.id === "a").name, "A独立标签");
  assert.deepEqual(rows.filter((row) => row.taskEntry).map((row) => row.taskEntry.id), ["b", "d"]);
  assert.equal(rows.some((row) => row.id === "hidden"), false);
  assert.equal(nodes(findDay(build(tasks, versions, "2026-10-14"), "2026-10-14")).some((row) => row.id === "a"), false);
});

test("conversion responses replace other date snapshots and preserve independent label edits", () => {
  const old = [version("2026-10-12", [{ id: "1", contentTaskId: "a", displayType: "task" }]),
    version("2026-10-13", [{ id: "2", contentTaskId: "a", displayType: "task" }])];
  const saved = applyTodoTimelineMutation({ versions: old }, { timelineVersion: {
    ...version("2026-10-13", [{ id: "2", name: "A标签", keepVisible: true }]),
    preservedVersions: [version("2026-10-12", [{ id: "1", name: "A标签", keepVisible: true }])],
  } }, "2026-10-13");
  const changed = applyTodoTimelineMutation({ versions: saved.todoTimelineVersions }, {
    timelineVersion: version("2026-10-13", [{ id: "2", name: "只改今天", keepVisible: true }]),
  }, "2026-10-13");
  const projection = build([], changed.todoTimelineVersions);
  assert.equal(nodes(findDay(projection, "2026-10-12"))[0].name, "A标签");
  assert.equal(nodes(findDay(projection, "2026-10-13"))[0].name, "只改今天");
  assert.equal(projection.taskInstances.length, 0);
});
