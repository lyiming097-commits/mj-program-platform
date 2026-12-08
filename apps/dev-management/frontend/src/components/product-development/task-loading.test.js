import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { buildTaskBoardProjects, buildTaskEmployeeIndex, mergeTaskList, mergeTaskRecord } from "./task-loading.js";
import { projectCardSummary } from "./project-loading.js";
import { taskRowsForStartedStages } from "./task-stage-visibility.js";

test("task joins preserve identity, source order, current stage visibility and permission snapshots", () => {
  const projects = [
    { id: 1, name: "同名", currentStageId: 11, access: { canEdit: true }, stages: [{ id: 11 }, { id: 12 }] },
    { id: 2, name: "同名", currentStageId: 21, stages: [{ id: 21 }] },
  ];
  const tasks = [
    { id: 101, projectId: 1, stageId: 12 }, { id: 102, projectId: "1", stageId: "11" },
    { id: 201, projectId: 2, stageId: 21 }, { id: 103, projectId: 1, stageId: 999 },
  ];
  const joined = buildTaskBoardProjects(projects.map(projectCardSummary), tasks);
  assert.deepEqual(joined.map((project) => project.tasks.map((task) => task.id)), [[101, 102, 103], [201]]);
  assert.deepEqual(taskRowsForStartedStages(joined[0]).map((task) => task.id), [102, 103]);
  assert.deepEqual(joined[0].access, projects[0].access);
  joined[0].tasks[0].stageIndex = 9;
  assert.equal(tasks[0].stageIndex, undefined);
});

test("list refresh retains hydrated attachments while authoritative detail can remove them", () => {
  const previous = [{ id: 1, name: "旧标题", attachments: [{ id: 2 }], _attachmentsLoaded: true }, { id: 9 }];
  const [merged] = mergeTaskList(previous, [{ id: 1, name: "新标题", attachments: [], _attachmentsLoaded: false }]);
  assert.equal(merged.name, "新标题");
  assert.deepEqual(merged.attachments, [{ id: 2 }]);
  assert.equal(merged._attachmentsLoaded, true);
  assert.deepEqual(mergeTaskRecord(merged, { id: 1, attachments: [], _attachmentsLoaded: true }).attachments, []);
  assert.deepEqual(mergeTaskList(previous, []), []);
});

test("employee lookups reuse options and retain unique-name and historical fallback semantics", () => {
  const employees = [{ userId: "1", name: "张工" }, { userId: "2", name: "同名" }, { userId: "3", name: "同名" }];
  const options = employees.map((employee) => ({ value: employee.userId, label: employee.name }));
  const index = buildTaskEmployeeIndex(employees, options);
  assert.equal(index.selectValue("", "张工"), "1");
  assert.equal(index.selectValue("", "同名"), "snapshot:同名");
  assert.equal(index.selectValue("missing", "历史人员"), "missing");
  assert.equal(index.optionsFor("1"), options);
  assert.equal(index.optionsFor("missing", "历史人员"), index.optionsFor("missing", "历史人员"));
  assert.equal(index.optionsFor("missing", "历史人员")[0].label, "历史人员");
  assert.equal(buildTaskEmployeeIndex([], []).selectValue("1", "张工"), "1");
});

test("task loading uses cards, independent resource retries and authoritative write protection", () => {
  const board = readFileSync(new URL("./TasksBoard.vue", import.meta.url), "utf8");
  assert.doesNotMatch(board, /listProjects\(|Promise\.allSettled|useActivePageRefresh/);
  assert.match(board, /fetch: \(\) => listProjectCards\(\)/);
  assert.match(board, /return loaders\[key\]\.load\(\)/);
  assert.match(board, /writeRevision !== taskWriteRevision/);
  assert.match(board, /@project-saved="handleProjectSaved"/);
  assert.match(board, /@project-deleted="handleProjectDeleted"/);
  assert.match(board, /taskById\.value\.get\(String\(task.id\)\)/);
});
