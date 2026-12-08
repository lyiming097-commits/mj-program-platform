import assert from "node:assert/strict";
import test from "node:test";
import { nestPersonalMasterMemo, selectedTodoTimelineDay, todoTimelineDayPickerTree } from "./taskTodoTimelineDayPicker.js";
import { createTreeLayout, TREE_LAYOUT, timelineDayPickerOutlet } from "./treeLayout.js";
import { selectPersonalTaskFilters } from "./taskPersonalTaskFilters.js";
import { supportsRelativeTreeDrop } from "./taskTreeDrop.js";

const days = Array.from({ length: 7 }, (_, index) => ({ date: `2026-10-${12 + index}` }));
const dayId = (date) => `todo-timeline:day:2026-10:${date}`;
const tree = { id: "forest", hidden: true, children: [{
  id: "todo-timeline:root", title: "个人工作", fixedRoot: true, children: [{
  id: "todo-timeline:month-picker", timelineMonthKey: "2026-10", timelineWeekKey: "2026-W42",
  timelineMonthOptions: [], timelineWeekOptions: [], timelineWeekRange: "10月12日～10月18日", children: [{
    id: "todo-timeline:week:2026-10:2026-W42", children: days.map((day, index) => ({
      id: dayId(day.date), timelineDate: day.date, title: `星期${index + 1}`,
      children: [{ id: `task-${index}`, kind: "task" }],
    })),
  }],
}] }] };

test("separate memo navigation shows disjoint branches without changing stored identities", () => {
  const shared = structuredClone(tree);
  const memo = { id: "memo", title: "备忘录", timelineMemoRoot: true, timelineCategoryId: "42",
    timelineType: "category", canCreateTask: true, children: [{ id: "memo-task", kind: "task" }] };
  shared.children[0].children[0].children[0].children[0].children.push(memo);
  const before = structuredClone(shared);
  const options = { monthKey: "2026-10", weekKey: "2026-W42", date: days[0].date, separateMemo: true,
    calendar: { unfinishedCounts: { master: 1, memo: 1 }, memoOption: { id: "memo", label: "备忘录" } } };
  const plans = todoTimelineDayPickerTree(shared, { ...options, masterSelected: true }).children[0];
  const notes = todoTimelineDayPickerTree(shared, { ...options, memoSelected: true }).children[0];
  assert.deepEqual(plans.children[0].children.map(row => row.id), ["task-0"]);
  assert.equal(notes.children[0].id, memo.id);
  assert.equal(notes.children[0].timelineCategoryId, "42");
  assert.equal(notes.children[0].canCreateTask, true);
  assert.equal(notes.children[0].timelinePersonalTaskRoot, true);
  assert.deepEqual(notes.children[0].children, memo.children);
  for (const panel of [plans, notes]) {
    assert.equal(panel.timelineMemoOption.label, "备忘录");
    assert.equal(panel.timelineMasterOption, true);
    assert.equal(panel.timelineAllOption, false);
    assert.equal(panel.timelineIncomingOption, false);
    assert.equal(panel.timelineOutgoingOption, undefined);
    assert.equal(panel.timelineMemoUnfinishedCount, 1);
  }
  assert.equal(createTreeLayout(plans).nodes[0].height, createTreeLayout(notes).nodes[0].height);
  assert.deepEqual(shared, before);
});

test("separate legacy memo keeps its namespace without presenting automatic intake", () => {
  const source = structuredClone(tree);
  const day = source.children[0].children[0].children[0].children[0];
  day.children.push({ id: "incoming", timelineDefaultRole: "incoming", children: [{ id: "received", kind: "task" }] });
  source.children.push({ id: "scope-root:memo", title: "备忘录", treeViewId: "20", children: [{ id: "note" }] });
  const options = { monthKey: "2026-10", weekKey: "2026-W42", date: days[0].date, separateMemo: true,
    calendar: { unfinishedCounts: { memo: 1 } } };
  const plans = nestPersonalMasterMemo(todoTimelineDayPickerTree(source, { ...options, masterSelected: true })).children[0];
  const memo = todoTimelineDayPickerTree(source, { ...options, memoSelected: true }).children[0].children[0];
  assert.deepEqual(plans.children[0].children.map(row => row.id), ["task-0"]);
  assert.equal(plans.timelineMemoUnfinishedCount, 0);
  assert.equal(todoTimelineDayPickerTree(source, options).children[0].timelineMemoUnfinishedCount, 0,
    "legacy memo badge excludes automatic intake even when a date is selected");
  assert.equal(memo.treeViewId, "20");
  assert.deepEqual(memo.children.map(row => row.id), ["note"]);
  assert.equal(day.children.at(-1).id, "incoming", "presentation does not delete stored intake");
});

test("uses saved day, legacy expanded day, today or first date within the selected week", () => {
  const collapsedIds = new Set(days.map((day) => dayId(day.date)));
  const options = { monthKey: "2026-10", collapsedIds, today: days[2].date };
  assert.equal(selectedTodoTimelineDay(days, options).date, days[2].date);
  collapsedIds.delete(dayId(days[4].date));
  assert.equal(selectedTodoTimelineDay(days, options).date, days[4].date);
  assert.equal(selectedTodoTimelineDay(days, { ...options, date: days[6].date }).date, days[6].date);
  assert.equal(selectedTodoTimelineDay(days, { ...options, date: "2025-01-01" }).date, days[4].date);
  assert.equal(selectedTodoTimelineDay([], options), null);
});

test("shared memo stays a real branch, with no independent duplicate in collection selections", () => {
  const shared = structuredClone(tree);
  shared.children[0].children[0].children[0].children[0].children.push({
    id: 'memo', title: '备忘录', timelineMemoRoot: true, timelineType: 'category', children: [] });
  const options = { monthKey: '2026-10', weekKey: '2026-W42', date: days[0].date };
  for (const selection of [{ masterSelected: true }, { allSelected: true }, {}]) {
    const panel = todoTimelineDayPickerTree(shared, { ...options, ...selection }).children[0];
    assert.equal(panel.children.length, 1);
    assert.equal(panel.children[0].children.filter(row => row.timelineMemoRoot).length, 1);
  }
  const board = todoTimelineDayPickerTree(shared, { ...options, memoSelected: true, memoAlongsideTasks: false }).children[0];
  assert.equal(board.children[0].id, 'memo');
  assert.equal(board.timelineMemoSelected, true);
});

test("one stable calendar connects the selected date root to its children without changing the logical tree", () => {
  const original = structuredClone(tree);
  const projected = todoTimelineDayPickerTree(tree, { monthKey: "2026-10", weekKey: "2026-W42", date: days[3].date });
  const panel = projected.children[0];
  assert.equal(projected.children.length, 1);
  assert.equal(panel.id, "todo-timeline:root");
  assert.equal(panel.timelineNavigationTitle, "个人工作");
  assert.equal(panel.timelineCalendar, true);
  assert.equal(panel.children.length, 1);
  const selection = panel.children[0];
  assert.equal(selection.id, dayId(days[3].date));
  assert.equal(selection.title, "星期4 10月15日");
  assert.equal(selection.fixedRoot, true);
  assert.equal(selection.canRenameRoot, false);
  assert.equal(selection.collapsible, false);
  assert.equal(selection.timelineCalendar, undefined);
  assert.equal(selection.children[0].id, "task-3");
  assert.deepEqual(tree, original);
});

test("calendar stays fixed open, uses one connector and preserves branch folding", () => {
  const projected = todoTimelineDayPickerTree(structuredClone(tree), { monthKey: "2026-10", weekKey: "2026-W42", date: days[0].date });
  const legacyCollapsed = ["todo-timeline:root", "todo-timeline:month-picker", dayId(days[0].date)];
  const layout = createTreeLayout(projected, legacyCollapsed);
  const panel = layout.nodes[0];
  assert.deepEqual(layout.nodes.map((node) => node.id), ["todo-timeline:root", dayId(days[0].date), "task-0"]);
  assert.equal(panel.width, TREE_LAYOUT.timelineCalendarWidth);
  assert.equal(layout.edges[0].y1, panel.y + timelineDayPickerOutlet(panel.source));
  assert.equal(layout.nodes[1].x - panel.x - panel.width, TREE_LAYOUT.horizontalGap);
  const task = projected.children[0].children[0].children[0];
  task.children = [{ id: "label", kind: "category", children: [{ id: "nested-task", kind: "task" }] }];
  assert.equal(createTreeLayout(projected, legacyCollapsed).nodes.length, 5);
  assert.equal(createTreeLayout(projected, [...legacyCollapsed, "label"]).nodes.length, 4);
  assert.equal(createTreeLayout(projected, [...legacyCollapsed, task.id]).nodes.length, 3);
});

test("calendar coordinates stay fixed when full-tree branches grow, resize or fold", () => {
  const projected = todoTimelineDayPickerTree(tree, { monthKey: "2026-10", weekKey: "2026-W42", date: days[0].date });
  const calendar = projected.children[0];
  const initial = createTreeLayout(projected).nodes[0];
  calendar.children[0].children = Array.from({ length: 40 }, (_, index) => ({
    id: `branch-${index}`, kind: "task", children: [{ id: `child-${index}`, kind: "task" }],
  }));
  for (const source of [calendar, projected]) {
    for (const collapsed of [[], ["branch-0", "branch-1"]]) {
      const metrics = new Map([["branch-1", { width: 400, height: 180 }]]);
      const layout = createTreeLayout(source, collapsed, metrics);
      const panel = layout.nodes[0];
      assert.equal(panel.x, initial.x);
      assert.equal(panel.y, initial.y, "a larger task tree must not require a counter-pan to keep the calendar still");
      assert.ok(layout.bounds.minY < panel.y, "upper branches are included in the canvas/minimap bounds");
      assert.ok(layout.bounds.maxY > panel.y + panel.height);
      const byId = new Map(layout.nodes.map(node => [node.id, node]));
      for (const edge of layout.edges) {
        const parent = byId.get(edge.parentId), child = byId.get(edge.childId);
        assert.equal(edge.y1, parent.y + parent.height / 2);
        assert.equal(edge.y2, child.y + child.height / 2);
        assert.ok(child.y >= layout.bounds.minY && child.y + child.height <= layout.bounds.maxY);
      }
    }
  }
});

test("memo is a sibling below my tasks, with its own capabilities and no calendar entry", () => {
  const withMemo = structuredClone(tree);
  withMemo.children.push({ id: "scope-root:memo", title: "备忘录", treeViewId: "20",
    canCreateTask: true, canCreateCategory: true, canAcceptDrop: true, children: [{ id: "memo-task" }] });
  const options = { monthKey: "2026-10", weekKey: "2026-W42", date: days[0].date };
  const all = todoTimelineDayPickerTree(withMemo, { ...options, allSelected: true });
  assert.equal(all.children.length, 1);
  assert.equal(all.children[0].children[0].title, "我的任务");
  assert.equal(all.children[0].children[0].children[0].id, "task-0");
  assert.deepEqual(all.children[0].children.map(({ title }) => title), ["我的任务", "备忘录"]);
  assert.equal(all.children[0].timelineMemoOption, null);
  assert.equal(all.children[0].children[1].treeViewId, "20");
  for (const weekSelected of [false, true]) {
    const date = todoTimelineDayPickerTree(withMemo, { ...options, weekSelected }).children[0];
    assert.equal(date.timelineMemoOption, null);
    assert.equal(date.children.some(({ id }) => id === "scope-root:memo"), false);
  }
  const memo = todoTimelineDayPickerTree(withMemo, { ...options, memoSelected: true, memoAlongsideTasks: false });
  assert.equal(memo.children.length, 1);
  assert.equal(memo.children[0].timelineMemoOption.label, "备忘录");
  const content = memo.children[0].children[0];
  assert.equal(content.id, "scope-root:memo");
  assert.equal(content.title, "备忘录");
  assert.equal(content.treeViewId, "20");
  assert.equal(content.canCreateTask, true);
  assert.equal(content.canAcceptDrop, true);
  assert.equal(content.children[0].id, "memo-task");
});

test("master nests its existing memo last and collects inboxes by role without changing storage", () => {
  const source = structuredClone(tree);
  const day = source.children[0].children[0].children[0].children[0];
  const inbox = (id, role) => ({ id, title: "已改名的收纳", kind: "category", timelineDefaultRole: role,
    timelineProjection: true, timelineCategoryId: id, children: [{ id: `${id}:task`, isReference: true }] });
  const incoming = inbox("incoming", "incoming"), external = inbox("external", "external-created");
  day.children = [incoming, { id: "ordinary", title: "他人交办我的" }, external,
    { ...inbox("converted", "incoming"), timelineContentTaskId: "42" }, { id: "draft", quickCreate: true }];
  source.children.push({ id: "scope-root:memo", title: "备忘录", treeViewId: "20", canCreateTask: true,
    canCreateCategory: true, canAcceptDrop: true, children: [{ id: "memo-task", sourceViewKey: "memo" }] });
  const before = structuredClone(source);
  const options = { monthKey: "2026-10", weekKey: "2026-W42", date: days[0].date, masterSelected: true };
  const result = nestPersonalMasterMemo(todoTimelineDayPickerTree(source, options));
  const calendar = result.children[0], master = calendar.children[0], memo = master.children.at(-1);
  assert.equal(calendar.children.length, 1);
  assert.equal(master.title, "全部任务");
  assert.deepEqual(master.children.map(({ id }) => id), ["ordinary", "converted", "draft", "scope-root:memo"]);
  assert.deepEqual(memo.children.map(({ id }) => id), ["memo-task", "external", "incoming"]);
  assert.equal(memo.treeViewId, "20");
  assert.equal(memo.fixedRoot, true);
  assert.equal(memo.canRenameRoot, false);
  assert.equal(memo.timelineSelectionRoot, false);
  assert.equal(memo.canCreateTask, true);
  assert.equal(supportsRelativeTreeDrop(memo), false);
  assert.equal(supportsRelativeTreeDrop(memo.children[1]), false, "no ambiguous same-level drop into the display-only parent");
  assert.deepEqual(memo.children[1], { ...external, relativeDropDisabled: true });
  assert.deepEqual(memo.children[2], { ...incoming, relativeDropDisabled: true });
  assert.deepEqual(source, before);
  assert.deepEqual(nestPersonalMasterMemo(result), result, "projection is idempotent");
  const layout = createTreeLayout(result);
  assert.deepEqual(layout.edges.filter((edge) => edge.parentId === memo.id).map((edge) => edge.childId),
    ["memo-task", "external", "incoming"]);
});

test("empty master keeps its fixed memo; dates, my tasks, board and missing memo namespaces stay unchanged", () => {
  const source = structuredClone(tree);
  source.children.push({ id: "scope-root:memo", title: "备忘录", treeViewId: "20", children: [] });
  source.children[0].children[0].children[0].children[0].children = [];
  const options = { monthKey: "2026-10", weekKey: "2026-W42", date: days[0].date };
  const master = nestPersonalMasterMemo(todoTimelineDayPickerTree(source, { ...options, masterSelected: true }));
  assert.equal(master.children[0].children[0].children.at(-1).id, "scope-root:memo");
  for (const flags of [{}, { weekSelected: true }, { allSelected: true },
    { masterSelected: true, memoAlongsideTasks: false }, { memoSelected: true, memoAlongsideTasks: false }]) {
    const projected = todoTimelineDayPickerTree(source, { ...options, ...flags });
    assert.equal(nestPersonalMasterMemo(projected), projected);
  }
  const missingMemo = todoTimelineDayPickerTree(tree, { ...options, masterSelected: true });
  assert.deepEqual(nestPersonalMasterMemo(missingMemo), missingMemo);
});

test("filter before nesting preserves original memo tasks without bypassing master membership for inboxes", () => {
  const ownTask = (id, extra = {}) => ({ id, kind: "task", taskId: id, isTask: true,
    createdByUserId: "me", assignees: [{ userId: "me" }], children: [], ...extra });
  const memoTask = ownTask("memo-task", { sourceViewKey: "memo" });
  const input = { timelineCalendar: true, timelineMasterSelected: true, children: [
    { id: "master", personalCollectionMode: "master", personalCollectionOwner: "me", children: [
      { id: "external", timelineDefaultRole: "external-created", children: [ownTask("mine"),
        ownTask("unrelated", { createdByUserId: "other", assignees: [{ userId: "other" }] })] }] },
    { id: "scope-root:memo", children: [memoTask] },
  ] };
  const result = nestPersonalMasterMemo(selectPersonalTaskFilters(input, {}, "2026-11-04"));
  const memo = result.children[0].children[0];
  assert.equal(memo.children[0], memoTask);
  assert.deepEqual(memo.children[1].children.map(({ id }) => id), ["mine"]);
  assert.equal(result.children.length, 1);
});

test("week selection shows all seven date roots and keeps their original identities and contents", () => {
  const projected = todoTimelineDayPickerTree(tree, { monthKey: "2026-10", weekKey: "2026-W42",
    date: days[0].date, weekSelected: true });
  const calendar = projected.children[0];
  assert.equal(calendar.timelineWeekSelected, true);
  assert.equal(calendar.timelineSelectedWeekKey, "2026-W42");
  assert.equal(calendar.children.length, 7);
  assert.deepEqual(calendar.children.map((node) => node.id), days.map((day) => dayId(day.date)));
  assert.deepEqual(calendar.children.map((node) => node.children[0].id), days.map((_, i) => `task-${i}`));
  assert.ok(calendar.children.every((node) => node.collapsible));
  const layout = createTreeLayout(projected);
  assert.equal(layout.nodes.length, 15);
  const folded = createTreeLayout(projected, [dayId(days[0].date), dayId(days[2].date)]);
  assert.deepEqual(folded.nodes.filter((node) => node.source.timelineSelectionRoot).map((node) => node.id),
    days.map((day) => dayId(day.date)), "folding dates keeps all seven roots");
  assert.deepEqual(folded.nodes.filter((node) => node.source.kind === "task").map((node) => node.id),
    ["task-1", "task-3", "task-4", "task-5", "task-6"], "each date hides only its own contents");
  const previous = createTreeLayout(todoTimelineDayPickerTree(tree, {
    monthKey: "2026-10", weekKey: "2026-W42", date: days[0].date })).nodes[0];
  assert.equal(layout.nodes[0].x, previous.x);
  assert.equal(layout.nodes[0].y, previous.y);
  assert.deepEqual(layout.edges.filter((edge) => edge.parentId === "todo-timeline:root")
    .map((edge) => edge.childId), days.map((day) => dayId(day.date)));
});

test("daily inbox is a last calendar sibling; week reminders survive folding their receipt dates", () => {
  const source = structuredClone(tree);
  const sourceDays = source.children[0].children[0].children[0].children;
  sourceDays.forEach((day, index) => day.children.push({
    id: `inbox-${index}`, title: "他人交办我的", kind: "map", timelineDailyInbox: true,
    timelineDate: day.timelineDate, fixedRoot: true, canManage: false, canMove: false,
    children: index < 2 ? [{ id: `incoming-${index}`, kind: "task", timelineDate: day.timelineDate }] : [],
  }));
  const original = structuredClone(source);
  const options = { monthKey: "2026-10", weekKey: "2026-W42", date: days[0].date };
  const single = todoTimelineDayPickerTree(source, options).children[0];
  assert.deepEqual(single.children.map((node) => node.id), [dayId(days[0].date), "inbox-0"]);
  assert.deepEqual(single.children[0].children.map((node) => node.id), ["task-0"]);
  assert.equal(single.children[1].canMove, false);
  const week = todoTimelineDayPickerTree(source, { ...options, weekSelected: true }).children[0];
  assert.equal(week.children.length, 8);
  assert.equal(week.children.at(-1).id, "inbox-0");
  assert.deepEqual(week.children.at(-1).children.map((node) => node.id), ["incoming-0", "incoming-1"]);
  const layout = createTreeLayout(week, [dayId(days[0].date), dayId(days[1].date)]);
  assert.ok(layout.nodes.some((node) => node.id === "incoming-0"));
  assert.ok(layout.nodes.some((node) => node.id === "incoming-1"));
  assert.ok(layout.edges.some((edge) => edge.parentId === "todo-timeline:root" && edge.childId === "inbox-0"));
  assert.deepEqual(source, original, "promotion never writes back a different daily arrangement");
});

test("incoming selection reuses the readonly source-group root and keeps empty navigation available", () => {
  const logical = structuredClone(tree);
  const day = logical.children[0].children[0].children[0].children[0];
  const inbox = { id: "incoming-root", title: "他人交办我的", timelineDate: days[0].date,
    timelineUncategorized: true, timelineIncomingGroup: true,
    canCreateTask: false, canCreateCategory: false, canAcceptDrop: false,
    children: [{ id: "department", title: "产品部", children: [{ id: "incoming-task" }] }] };
  day.children.push(inbox);
  const options = { monthKey: "2026-10", weekKey: "2026-W42", date: days[0].date };
  const calendar = todoTimelineDayPickerTree(logical, { ...options, incomingSelected: true }).children[0];
  const content = calendar.children[0];
  assert.equal(calendar.timelineIncomingSelected, true);
  assert.equal(calendar.timelineSelectionId, inbox.id);
  assert.equal(content.id, inbox.id);
  assert.equal(content.title, "他人交办我的");
  assert.equal(content.canCreateTask, false);
  assert.equal(content.canAcceptDrop, false);
  assert.equal(content.collapsible, false);
  assert.equal(content.children[0].children[0].id, "incoming-task");
  assert.equal(day.children[0].id, "task-0", "local work remains in the logical tree");
  inbox.children = [];
  const empty = todoTimelineDayPickerTree(logical, { ...options, incomingSelected: true }).children[0];
  assert.equal(empty.children[0].id, inbox.id);
  assert.deepEqual(empty.children[0].children, []);
  const normal = todoTimelineDayPickerTree(logical, options).children[0];
  assert.equal(normal.timelineIncomingOption, true);
  assert.equal(createTreeLayout(normal).nodes[0].height, createTreeLayout(empty).nodes[0].height);
});

test("the removed long-task entry cannot replace the selected date", () => {
  const logical = structuredClone(tree);
  const longRoot = { id: "todo-timeline:long-tasks", title: "长期任务", fixedRoot: true,
    canCreateTask: false, canCreateCategory: false, canAcceptDrop: false,
    children: [{ id: "todo-timeline:long-tasks:overdue", title: "逾期", children: [{ id: "long-task" }] }] };
  logical.children[0].children.push(longRoot);
  const original = structuredClone(logical);
  const options = { monthKey: "2026-10", weekKey: "2026-W42", date: days[0].date };
  const selected = todoTimelineDayPickerTree(logical, { ...options, longSelected: true }).children[0];
  assert.equal(selected.timelineSelectionId, dayId(days[0].date));
  assert.equal(selected.timelineLongOption, undefined);
  assert.equal(selected.children[0].id, dayId(days[0].date));
  assert.deepEqual(logical, original);
});
