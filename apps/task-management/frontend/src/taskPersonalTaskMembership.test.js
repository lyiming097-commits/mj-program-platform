import assert from "node:assert/strict";
import test from "node:test";
import { personalTaskMembership, personalTaskSource } from "./taskPersonalTaskMembership.js";
import { buildTaskTodoTimelineProjection } from "./taskTodoTimelineProjection.js";
import { filterPersonalTaskTree } from "./taskPersonalTaskFilters.js";
import { personalTaskUnfinishedCounts } from "./taskPersonalTaskCounts.js";

const today = "2026-11-03";
const task = (id, creator = "me", responsible = "me", extra = {}) => ({ id, content: id, isTask: true,
  createdBy: creator, assignees: responsible ? [{ userId: responsible, userName: responsible }] : [],
  workflowStage: "processing", startDate: today, ...extra });
const modes = ["all", "incoming", "outgoing"];
test("single responsible person and actual creator define the three memberships", () => {
  for (const [creator, responsible, expected] of [
    ["me", "me", [true, false, false]], ["me", "", [true, false, true]],
    ["me", "other", [false, false, true]], ["other", "me", [false, true, false]],
    ["other", "", [false, false, false]], ["other", "other", [false, false, false]],
    ["", "me", [false, false, false]],
  ]) {
    const item = task("a", creator, responsible, { originUserId: "me", personalWorkOwnerId: "me" });
    assert.deepEqual(modes.map((mode) => personalTaskMembership(item, mode, "me")), expected, `${creator}/${responsible}`);
  }
  for (const flags of [{ sourceViewKey: "memo" }, { isTask: false }, { isDeleted: true },
    { isProjectionContext: true }, { canViewDetails: false }, { detailsRedacted: true }]) {
    assert.ok(modes.every((mode) => !personalTaskMembership(task("hidden", "me", "", flags), mode, "me")));
  }
  assert.equal(personalTaskSource(task("empty", "me", ""), "outgoing", "me").name, "未指定负责人");
  assert.equal(personalTaskSource(task("dept", "me", "", { sourceScope: "department", sourceDepartmentId: "7" }), "outgoing", "me").key, "department:7");
});

const node = (row) => {
  const entry = row.task ? row : row.taskEntry;
  return { ...(entry?.task || {}), ...row, id: row.instanceId || row.id,
    taskId: entry?.id, kind: entry ? "task" : "category",
    children: [...(row.children || row.categories || []), ...(row.entries || [])].map(node) };
};
const ids = (root) => [root.taskId, ...(root.children || []).flatMap(ids)].filter(Boolean).sort();
const state = { effectiveDate: "0001-01-01", sharedTree: true, categories: [{ id: "project", name: "项目" }],
  taskPlacements: [{ taskId: "parent", categoryId: "project" }, { taskId: "seed", parentTaskId: "parent" },
    { taskId: "child", parentTaskId: "seed" }, { taskId: "sibling", parentTaskId: "parent" }], taskCategories: [] };
const rows = [task("parent", "other", "other", { planningHorizon: "long", workflowStage: "completed", timelineEndDate: "2026-11-01" }),
  task("seed", "me", "", { planningHorizon: "short" }),
  task("child", "other", "other", { planningHorizon: "long", startDate: "2026-12-01" }),
  task("sibling", "other", "other")];
function tree(tasks, mode, version = state) {
  const projection = buildTaskTodoTimelineProjection(tasks, today, { versions: [version], fullTree: true,
    fullTreeDate: today, collectionMode: mode, currentUserId: "me", calendarRange: { start: today, end: today } });
  const day = projection.years.flatMap((year) => year.months).flatMap((month) => month.weeks)
    .flatMap((week) => week.days).find((row) => row.date === today);
  const root = mode === "all" ? { children: [...day.categories, ...day.rootEntries].map(node) }
    : { ...node(day.categories[0]), timelineIncomingGroup: true };
  return { ...root, timelinePersonalTaskRoot: true, personalCollectionMode: mode, personalCollectionOwner: "me" };
}
test("identity intersects status and horizon before carrying every descendant and single ancestor path", () => {
  const snapshot = structuredClone({ rows, state });
  for (const mode of ["all", "outgoing"]) {
    const root = tree(rows, mode);
    assert.deepEqual(ids(filterPersonalTaskTree(root, { status: "active", horizon: "short", today })), ["child", "parent", "seed"]);
    assert.deepEqual(ids(filterPersonalTaskTree(root, { status: "not_started", horizon: "long", today })), []);
    assert.deepEqual(ids(filterPersonalTaskTree(root, { status: "all", horizon: "long", today })), [], "carried tasks cannot seed new matches");
  }
  assert.deepEqual(ids(filterPersonalTaskTree(tree(rows, "incoming"), { status: "all", horizon: "all", today })), []);
  assert.deepEqual(personalTaskUnfinishedCounts(rows, today, { versions: [state], currentUserId: "me" }),
    { all: 2, incoming: 0, outgoing: 2 });
  assert.deepEqual({ rows, state }, snapshot, "collection groups never persist new references or alter hierarchy");
});
test("archive uses the whole real branch even when an unrelated sibling is not displayed", () => {
  const tasks = rows.map((row) => row.id === "seed" || row.id === "child"
    ? { ...row, workflowStage: "completed", timelineEndDate: "2026-11-01" } : row);
  assert.deepEqual(ids(filterPersonalTaskTree(tree(tasks, "outgoing"), { status: "archived", today })), []);
  assert.deepEqual(ids(filterPersonalTaskTree(tree(tasks, "outgoing"), { status: "active", today })), ["child", "parent", "seed"]);
});
test("shared content occurrences and multiple assignment sources have independent display IDs", () => {
  const tasks = [task("mine"), task("sent", "me", "a"), task("received", "b", "me"), task("unassigned", "me", "")];
  const version = { ...state, categories: [{ id: "original", name: "本体", contentTaskId: "sent", displayType: "task", isOriginal: true },
    { id: "reference", name: "引用", contentTaskId: "sent", displayType: "task", isOriginal: false }],
    taskPlacements: [{ taskId: "sent", hidden: true }] };
  const root = tree(tasks, "outgoing", version);
  assert.deepEqual(ids(filterPersonalTaskTree(root, { status: "all", horizon: "all", today })), ["sent", "sent", "unassigned"]);
  const allIds = (item) => [item.id, ...(item.children || []).flatMap(allIds)].filter(Boolean);
  assert.equal(new Set(allIds(root)).size, allIds(root).length);
  assert.deepEqual(personalTaskUnfinishedCounts(tasks, today, { versions: [version], currentUserId: "me" }),
    { all: 2, incoming: 1, outgoing: 2 });
});
