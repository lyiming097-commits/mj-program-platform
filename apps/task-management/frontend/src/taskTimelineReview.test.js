import assert from "node:assert/strict";
import { test } from "node:test";
import { buildTaskTodoTimelineProjection } from "./taskTodoTimelineProjection.js";
import { searchTodoTimeline } from "./taskTodoTimelineSearch.js";
import { mixedNodePath, datedTaskLocations, projectedDatedTaskLocations, sortTaskLocations } from "./taskNodeLocations.js";
import { groupPersonalTasksByHorizon } from "./taskPersonalTaskGroups.js";

const today = "2026-10-09";
const task = { id: "1", content: "合同核对", detailText: "跨月历史关键字", personalWorkOwnerId: "me",
  isTask: true, workflowStage: "processing", startDate: today, timelinePeriods: [
    { startDate: "2026-09-28", endDate: "2026-10-06", workflowStage: "completed" },
    { startDate: today, endDate: "", workflowStage: "processing" },
  ] };
const options = { currentUserId: "me", retainHistory: true, activeMonth: "2026-10", versions: [
  { effectiveDate: "0001-01-01", version: 1, categories: [], taskPlacements: [] },
] };

test("restart hides previous execution dates while retaining the current status", () => {
  const p = buildTaskTodoTimelineProjection([task], today, options);
  const month = p.years.find((y) => y.year === 2026).months.find((m) => m.key === "2026-10");
  const at = (day) => month.weeks.flatMap((w) => w.days).find((d) => d.date === day);
  assert.equal(at("2026-10-06").taskCount, 0);
  assert.equal(at("2026-10-05").taskCount, 0);
  assert.equal(at("2026-10-07").taskCount, 0);
  assert.equal(at("2026-10-08").taskCount, 0);
  assert.equal(at(today).rootEntries[0].workflowState, "processing");
});

test("daily references and incoming entries share current state across dates and execution rounds", () => {
  const now = "2026-10-14";
  const days = ["2026-10-13", now];
  for (const workflowStage of ["processing", "pending_confirmation", "completed", "terminated"]) {
    const current = { id: "shared", content: "同一任务", workflowStage, startDate: now,
      assigneeUserId: "me", originUserId: "sender", timelinePeriods: [
        { startDate: "2026-10-12", estimatedCompletionDate: "2026-10-16", endDate: "2026-10-13",
          workflowStage: "completed", supersededDate: now },
        { startDate: now, endDate: ["completed", "terminated"].includes(workflowStage) ? now : "", workflowStage },
      ] };
    const projection = buildTaskTodoTimelineProjection([current], now, {
      currentUserId: "me", activeMonth: "2026-10",
      versions: days.map((effectiveDate) => ({ effectiveDate, dateOnly: true,
        categories: ["a", "b"].map((id) => ({ id, name: "同一任务", contentTaskId: "shared", displayType: "task" })),
        taskPlacements: [{ taskId: "shared", hidden: true }],
      })),
    });
    for (const date of days) {
      const entries = projection.taskInstances.filter((entry) => entry.monthKey === "2026-10"
        && entry.effectiveDate === date && (entry.timelineNodeId || entry.incomingEntry));
      assert.equal(entries.length, date < now ? 0 : 3, "references and incoming entries respect the current start");
      assert.ok(entries.every((entry) => entry.task === current));
      assert.deepEqual([...new Set(entries.map((entry) => entry.workflowState))], date < now ? [] : [workflowStage]);
    }
    assert.equal(current.timelinePeriods[0].workflowStage, "completed", "historical records are not rewritten");
  }
});

test("server execution periods preserve the future not-started display state", () => {
  const future = { ...task, startDate: "2026-10-12", timelinePeriods: [
    { startDate: "2026-10-12", endDate: "", workflowStage: "processing" },
  ] };
  const p = buildTaskTodoTimelineProjection([future], today, options);
  const entry = p.taskInstances.find((row) => row.effectiveDate === "2026-10-12");
  assert.equal(entry.workflowState, "not_started");
});

test("search omits archived execution dates and retains valid dates across months", () => {
  const historyTask = { ...task, timelinePeriods: [
    { startDate: "2026-09-28", endDate: "2026-09-29", workflowStage: "completed" },
    { startDate: "2026-10-01", endDate: "2026-10-06", workflowStage: "completed" },
    task.timelinePeriods.at(-1),
  ] };
  const continuous = { id: "2", content: "跨月历史关键字", personalWorkOwnerId: "me",
    workflowStage: "processing", startDate: "2026-09-28", estimatedCompletionDate: "2026-10-06" };
  const results = searchTodoTimeline([historyTask, continuous], today, options, ["跨月历史关键字"]);
  assert.ok(!results.some((r) => r.nodeId.startsWith("task:todo-timeline:2026-09:") && r.nodeId.endsWith(":1")));
  assert.ok(results.some((r) => r.nodeId === "task:todo-timeline:2026-09:2026-09-28:2"));
  assert.ok(results.some((r) => r.nodeId === "task:todo-timeline:2026-10:2026-10-06:2"));
  assert.ok(results.some((r) => r.nodeId === "task:todo-timeline:2026-10:2026-10-09:1"));
  assert.ok(!results.some((r) => r.nodeId.includes("2026-10-07")));
  assert.equal(new Set(results.map((r) => r.nodeId)).size, results.length);
  assert.deepEqual(searchTodoTimeline([task], today, options, []), []);
});

test("mixed paths retain every alternating task and legacy label ancestor", () => {
  const nodes = new Map([["1", { id: "1", taskId: "11" }], ["3", { id: "3", taskId: "33", categoryId: "2" }]]);
  const labels = new Map([["2", { id: "2", name: "标签 B", parentNodeId: "1" }]]);
  const tasks = new Map([["11", { content: "父任务 A" }], ["33", { content: "子任务 C" }]]);
  assert.equal(mixedNodePath(nodes.get("3"), nodes, labels, tasks), "父任务 A > 标签 B > 子任务 C");
});

test("dated locations only count task cards from the requested day, including folded children", () => {
  const entry = (id, extra = {}) => ({ id: `task:${id}`, nodeId: id, title: "合同", kind: "task", taskId: "1", timelineDate: today, ...extra });
  const tree = { title: "个人工作", children: [{ title: "计划", children: [entry("a"), entry("b") ] },
    entry("label", { displayType: "label" }), entry("past", { timelineDate: "2026-10-06" })] };
  const rows = datedTaskLocations(tree, "1", today);
  assert.deepEqual(rows.map((r) => r.nodeId), ["a", "b"]);
  assert.equal(rows[0].pathText, "个人工作 > 计划 > 合同");
});

test("the authorized original precedes references regardless of view and current selection", () => {
  const rows = [
    { nodeId: "1", viewLabel: "公司任务", treeScope: "company", pathText: "公司引用", isCurrent: true },
    { nodeId: "2", viewLabel: "部门任务", treeScope: "department", pathText: "本体", isOriginal: true },
    { nodeId: "3", viewLabel: "个人工作", treeScope: "person", pathText: "个人引用" },
  ];
  assert.deepEqual(sortTaskLocations(rows).map((row) => row.nodeId), ["2", "1", "3"]);
  assert.equal(sortTaskLocations(rows.filter((row) => !row.isOriginal)).some((row) => row.isOriginal), false);
  assert.equal(rows[0].nodeId, "1", "sorting does not mutate the input list");
});

test("horizon projections list each real position once and retain distinct references", () => {
  const entry = (id, horizon) => ({ id: `task:${id}`, nodeId: id, title: "合同", kind: "task",
    taskId: "1", timelineDate: today, planningHorizon: horizon, workflowStage: "processing" });
  const root = groupPersonalTasksByHorizon({ id: "root", title: "我的任务", timelineDate: today,
    children: [{ id: "plan", title: "计划", children: [entry("a", "short"), entry("b", "long")] }] }, today);
  const rows = datedTaskLocations(root, "1", today);
  assert.deepEqual(rows.map((row) => row.nodeId), ["a", "b"]);
  assert.deepEqual(rows.map((row) => row.pathText), [
    "我的任务 > 进行中 > 短期任务 > 计划 > 合同",
    "我的任务 > 进行中 > 长期任务 > 计划 > 合同",
  ]);
});

test("remote personal locations use actual dated paths and stable original identity", () => {
  const source = { ...task, originalTodoCategoryId: "20" };
  const projection = buildTaskTodoTimelineProjection([source], today, { ...options, versions: [{
    effectiveDate: today, version: 1, categories: [
      { id: "10", name: "计划" },
      { id: "20", name: "合同核对", parentId: "10", contentTaskId: "1", displayType: "task" },
      { id: "30", name: "合同核对", contentTaskId: "1", displayType: "task" },
    ], taskPlacements: [{ taskId: "1", hidden: true }],
  }] });
  const rows = sortTaskLocations(projectedDatedTaskLocations(projection, "1", today));
  assert.equal(rows.length, 2);
  assert.equal(rows[0].nodeId, `todo-timeline:2026-10:${today}:node:20`);
  assert.equal(rows[0].isOriginal, true);
  assert.ok(rows[0].pathText.includes("计划 > 合同核对"));
  assert.equal(rows[1].isOriginal, false);
  assert.deepEqual(projectedDatedTaskLocations(projection, "1", "2026-10-07"), []);
});

test("location indexes retain only the selected plan or memo entry for the same task", () => {
  const projection = buildTaskTodoTimelineProjection([{ ...task, createdByUserId: "me" }], today,
    { ...options, fullTree: true, masterTree: true, collectionMode: "master", fullTreeDate: today, versions: [{
      effectiveDate: "0001-01-01", sharedTree: true, version: 1, categories: [
        { id: "10", name: "固定备忘录", defaultRole: "memo" },
        { id: "20", name: "备忘位置", parentId: "10", contentTaskId: "1", displayType: "task" },
        { id: "30", name: "计划位置", contentTaskId: "1", displayType: "task" },
        { id: "40", name: "自动收纳", defaultRole: "incoming", parentId: "10" },
        { id: "50", name: "收纳引用", contentTaskId: "1", displayType: "task", parentId: "40" },
      ], taskPlacements: [{ taskId: "1", hidden: true }],
    }] });
  const plans = projectedDatedTaskLocations(projection, "1", today, "2026-10", { collectionScope: "master" });
  const memo = projectedDatedTaskLocations(projection, "1", today, "2026-10", { collectionScope: "memo" });
  assert.deepEqual(plans.map(row => row.nodeId), [`todo-timeline:2026-10:${today}:node:30`]);
  assert.deepEqual(memo.map(row => row.nodeId), [`todo-timeline:2026-10:${today}:node:20`]);
  assert.ok(plans[0].pathText.startsWith("全部任务 > "));
  assert.ok(memo[0].pathText.startsWith("固定备忘录 > "));
});
