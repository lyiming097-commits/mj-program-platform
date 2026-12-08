import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { projectTasksShareOrderGroup, reorderProjectTasks, sortProjectDetailTasks } from "./project-task-order.js";

const component = readFileSync(new URL("./ProjectsBoard.vue", import.meta.url), "utf8");
const api = readFileSync(new URL("../../api/dev-management.js", import.meta.url), "utf8");

function task(id) {
  return { id, name: `任务 ${id}` };
}

test("project tasks reorder before or after a target without mutating the input", () => {
  const original = [task(1), task(2), task(3), task(4)];
  const movedDown = reorderProjectTasks(original, 1, 3, "after");
  const movedUp = reorderProjectTasks(original, 4, 2, "before");

  assert.deepEqual(movedDown.map((item) => item.id), [2, 3, 1, 4]);
  assert.deepEqual(movedUp.map((item) => item.id), [1, 4, 2, 3]);
  assert.equal(movedDown[2], original[0]);
  assert.deepEqual(original.map((item) => item.id), [1, 2, 3, 4]);
});

test("project task reorder ignores self, missing tasks and invalid placement", () => {
  const original = [task(1), task(2), task(3)];

  assert.deepEqual(reorderProjectTasks(original, 2, 2, "before"), original);
  assert.deepEqual(reorderProjectTasks(original, 9, 2, "before"), original);
  assert.deepEqual(reorderProjectTasks(original, 1, 9, "after"), original);
  assert.deepEqual(reorderProjectTasks(original, 1, 2, "middle"), original);
});

test("project detail exposes scoped drag and keyboard ordering controls", () => {
  assert.match(component, /GripVertical/);
  assert.match(component, /class="pd-project-task-drag-handle"/);
  assert.match(component, /:draggable="canReorderProjectTasks\(task\)"/);
  assert.match(component, /aria-keyshortcuts="ArrowUp ArrowDown"/);
  assert.match(component, /@dragstart\.stop="startProjectTaskDrag\(task, \$event\)"/);
  assert.match(component, /@dragover="dragProjectTaskOver\(task, \$event\)"/);
  assert.match(component, /@drop="dropProjectTask\(task, \$event\)"/);
  assert.match(component, /@keydown="handleProjectTaskKeydown\(task, \$event\)"/);
  assert.match(component, /role="status" aria-live="polite">\{\{ projectTaskOrderAnnouncement \}\}/);
  assert.match(component, /!projectLocked\.value[\s\S]*!saving\.value[\s\S]*currentStageTasks\.value\.length > 1/);
  assert.match(component, /previousTasks\.forEach\(\(item\) => \{ Object\.assign\(item, previousOrders\.get/);
  assert.match(component, /sameProjectTaskOrderGroup\(task, target\)/);
  assert.match(component, /completedTasks\?\.forEach/);
  assert.match(component, /restoreProjectTaskActionFocus\(focusedAction\)/);
  assert.match(component, /\.pd-task-table tr\.is-drop-before > td/);
  assert.match(component, /\.pd-task-table tr\.is-drop-after > td/);
});

test("project task due dates use a compact control only for valid October through December dates", () => {
  assert.match(component, /function compactTaskDueDate\(value\)/);
  assert.match(component, /month < 10 \|\| month > 12/);
  assert.match(component, /date\.getFullYear\(\) === year && date\.getMonth\(\) === month - 1 && date\.getDate\(\) === day/);
  assert.match(component, /:class="\{\s*'pd-table-date-control--compact': compactTaskDueDate\(task\.due\)\s*\}"/);
  assert.match(component, /\.pd-table-date-control--compact :deep\(\.pd-date-picker-control\)/);
  assert.match(component, /\.pd-table-date-control--compact :deep\(\.pd-date-picker-control span\)/);
  assert.match(component, /font-size: 11px/);
});

test("project task order is saved through the atomic stage endpoint", () => {
  assert.match(api, /export async function reorderProjectStageTasks\(projectId, stageId, taskIds, stages = \[\], completedTaskIds\)/);
  assert.match(api, /projects\/\$\{projectId\}\/stages\/\$\{stageId\}\/tasks\/reorder/);
  assert.match(api, /\{ taskIds: taskIds\.map\(Number\) \}/);
  assert.match(api, /payload.completedTaskIds = completedTaskIds.map\(Number\)/);
  assert.match(component, /await reorderProjectStageTasks\(/);
  assert.match(component, /nextTasks\.map\(\(item\) => item\.id\)/);
});

const ids = (items) => items.map((item) => item.id);

test("desktop separates all three completed states and sorts full completion timestamps", () => {
  const tasks = [
    { id: 1, sortOrder: 0, status: "提前完成", completedTimestamp: "2026-10-22T10:00:03Z", fixed: true },
    { id: 2, sortOrder: 2, status: "未开始" },
    { id: 3, sortOrder: 1, status: "完成", completedTimestamp: "2026-10-22T10:00:01Z" },
    { id: 4, sortOrder: 3, status: "延期完成", completedTimestamp: "2026-10-22T10:00:02Z" },
    { id: 5, sortOrder: 4, status: "进行中" },
  ];
  assert.deepEqual(ids(sortProjectDetailTasks(tasks)), [2, 5, 3, 4, 1]);
  assert.deepEqual(ids(tasks), [1, 2, 3, 4, 5]);
  assert.deepEqual(ids(sortProjectDetailTasks(tasks, {}, false)), [1, 3, 2, 4, 5]);
});

test("missing completion times come first and timestamp ties retain base order then ID", () => {
  const tasks = [
    { id: 3, sortOrder: 2, status: "完成", completedAt: "2026-10-22T10:00:00Z" },
    { id: 2, sortOrder: 2, status: "完成", completedAt: "2026-10-22T10:00:00Z" },
    { id: 4, sortOrder: 0, status: "完成", completedAt: "2026-10-22T10:00:00Z" },
    { id: 6, sortOrder: 6, status: "完成", completedAt: "invalid" },
    { id: 5, sortOrder: 5, status: "完成" },
  ];
  assert.deepEqual(ids(sortProjectDetailTasks(tasks)), [5, 6, 4, 2, 3]);
});

test("saved completed order overrides timestamps and subsequent completions append", () => {
  const tasks = [
    { id: 1, status: "完成", completedSortOrder: 1, completedAt: "2026-10-20" },
    { id: 2, status: "提前完成", completedSortOrder: 0, completedAt: "2026-10-21" },
    { id: 3, status: "完成", completedSortOrder: null, completedAt: "2026-10-22" },
    { id: 4, status: "延期完成", completedAt: "2026-10-23" },
  ];
  assert.deepEqual(ids(sortProjectDetailTasks(tasks)), [2, 1, 3, 4]);
  tasks[1] = { ...tasks[1], status: "进行中", completedAt: "", completedSortOrder: null };
  assert.deepEqual(ids(sortProjectDetailTasks(tasks)), [2, 1, 3, 4]);
  tasks[1] = { ...tasks[1], status: "完成", completedAt: "2026-10-24" };
  assert.deepEqual(ids(sortProjectDetailTasks(tasks)), [1, 3, 4, 2]);
});

test("order groups prohibit crossing completion boundaries only on desktop", () => {
  const incomplete = { status: "进行中" };
  const complete = { status: "提前完成" };
  assert.equal(projectTasksShareOrderGroup(incomplete, complete), false);
  assert.equal(projectTasksShareOrderGroup(complete, { status: "延期完成" }), true);
  assert.equal(projectTasksShareOrderGroup(incomplete, complete, {}, false), true);
  assert.equal(projectTasksShareOrderGroup(incomplete, null), false);
});
