import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { projectTaskCreateDraft, projectTaskCreateSortOrder, projectTaskCreateTitleError } from "./project-task-create.js";

test("supplementary tasks default to unassigned while preserving node/project deadline rules", () => {
  const project = { ownerUserId: "project-user", owner: "项目负责人", due: "2026-12-01" };
  const defaults = { status: "未开始", risk: "正常" };
  assert.deepEqual(projectTaskCreateDraft(project, { ownerUserId: "stage-user", owner: "节点负责人", plannedDue: "2026-11-01" }, 0, defaults), {
    name: "", detail: "", progress: "", assigneeUserId: "", owner: "", due: "2026-11-01", ...defaults,
  });
  assert.equal(projectTaskCreateDraft(project, {}, 0, defaults).due, "");
  assert.equal(projectTaskCreateDraft(project, {}, 1, defaults).due, project.due);
  assert.equal(projectTaskCreateDraft(project, {}, 1, defaults).assigneeUserId, "");
  assert.equal(projectTaskCreateDraft(project, {}, 1, defaults).owner, "");
  assert.equal(projectTaskCreateDraft(null, null, 0).due, "");
  assert.notStrictEqual(projectTaskCreateDraft(project, {}, 0), projectTaskCreateDraft(project, {}, 0));
});

test("task title is trimmed and required with a 255-character limit", () => {
  assert.equal(projectTaskCreateTitleError(" \n "), "请填写任务标题");
  assert.equal(projectTaskCreateTitleError("任".repeat(255)), "");
  assert.equal(projectTaskCreateTitleError("任".repeat(256)), "任务标题不能超过 255 个字符");
  assert.equal(projectTaskCreateTitleError(" 标题 "), "");
});

test("new tasks append after every task in the selected node, including completed tasks", () => {
  assert.equal(projectTaskCreateSortOrder([], 11), 0);
  assert.equal(projectTaskCreateSortOrder([
    { stageId: 11, sortOrder: 3 }, { stageId: "11", sortOrder: 9, status: "完成" },
    { stageId: 12, sortOrder: 100 },
  ], 11), 10);
});

test("creation integrates navigation guards and invalidates all project/task caches", () => {
  const source = readFileSync(new URL("./ProjectsBoard.vue", import.meta.url), "utf8");
  assert.match(source, /taskCreateContext\.value =/);
  assert.match(source, /<ProjectTaskCreateDialog[\s\S]*@created="handleSupplementaryTaskCreated"/);
  assert.match(source, /function handleSupplementaryTaskCreated\(task\)[\s\S]*publishProjectChange\(project\)/);
  assert.match(source, /function requestLeave\(action\)[\s\S]*taskCreateDialogRef\.value\?\.requestLeave\(action\)/);
  assert.match(source, /hasPendingChanges: \(\)[\s\S]*taskCreateDialogRef\.value\?\.hasPendingChanges/);
  const dialog = readFileSync(new URL("./ProjectTaskCreateDialog.vue", import.meta.url), "utf8");
  assert.ok(dialog.indexOf("await createProjectTask(") < dialog.indexOf("uploadQueue.enqueueMany("));
  assert.match(dialog, /identity !== props\.identity/);
  assert.match(dialog, /sortOrder: projectTaskCreateSortOrder/);
  assert.match(dialog, /fixed: false/);
  assert.doesNotMatch(dialog, /completedAt:|completedByUserId:/);
});
