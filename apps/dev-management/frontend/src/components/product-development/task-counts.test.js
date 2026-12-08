import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { taskRowsForStartedStages } from "./task-stage-visibility.js";

const tasks = readFileSync(new URL("./TasksBoard.vue", import.meta.url), "utf8");
const taskTable = readFileSync(new URL("./TaskManagementTable.vue", import.meta.url), "utf8");
const groupStyles = readFileSync(new URL("./task-group-styles.css", import.meta.url), "utf8");

const project = {
  id: 10,
  name: "项目A",
  type: "研发",
  currentStageId: 2,
  stageIndex: 1,
  stages: [
    { id: 1, name: "设计" },
    { id: 2, name: "开发" },
    { id: 3, name: "测试" },
  ],
  tasks: [
    { id: 11, stageId: 1, name: "设计任务", status: "未开始" },
    { id: 12, stageId: 2, name: "开发任务", status: "完成" },
    { id: 13, stageId: 3, name: "测试任务", status: "未开始" },
    { id: 14, stageId: 3, name: "提前完成的测试任务", status: "完成" },
  ],
};

test("task management shows current and earlier stages, preserving source indices", () => {
  const rows = taskRowsForStartedStages(project);
  assert.deepEqual(rows.map((task) => task.id), [11, 12]);
  assert.deepEqual(rows.map((task) => task.taskIndex), [0, 1]);
  assert.deepEqual(rows.map((task) => task.stage), ["设计", "开发"]);
  assert.deepEqual(rows.map((task) => task.projectId), [10, 10]);
  assert.equal(rows.filter((task) => task.status !== "完成").length, 1);

  const withHiddenMiddle = { ...project, tasks: [project.tasks[2], project.tasks[0], project.tasks[1]] };
  assert.deepEqual(taskRowsForStartedStages(withHiddenMiddle).map((task) => task.taskIndex), [1, 2]);
});

test("task management responds to project advancement, rollback and completion", () => {
  assert.deepEqual(taskRowsForStartedStages({ ...project, currentStageId: 3, stageIndex: 0 }).map((task) => task.id), [11, 12, 13, 14]);
  assert.deepEqual(taskRowsForStartedStages({ ...project, currentStageId: 1, stageIndex: 2 }).map((task) => task.id), [11]);
  assert.deepEqual(taskRowsForStartedStages({ ...project, currentStageId: null, stageIndex: 2 }).map((task) => task.id), [11, 12, 13, 14]);
});

test("future-node tasks appear only when modified or manually added", () => {
  const futureTasks = [
    { id: 31, stageId: 3, name: "默认未来任务" },
    { id: 32, stageId: 3, name: "已编辑未来任务", isModified: true },
    { id: 33, stageId: 3, name: "手动补充任务", isModified: true },
    { id: 34, stageId: 2, name: "当前节点任务" },
  ];
  const rows = taskRowsForStartedStages({ ...project, tasks: futureTasks });

  assert.deepEqual(rows.map((task) => task.id), [32, 33, 34]);
});

test("missing stage data stays visible, while known future stages stay hidden", () => {
  const withHistoricalTasks = {
    ...project,
    tasks: [
      { id: 20, stageId: 999, stageIndex: null, name: "未知节点任务" },
      { id: 21, stageIndex: "开发", name: "历史名称节点任务" },
      { id: 22, stageIndex: 2, name: "未来节点任务" },
      { id: 23, stageId: 2, stageIndex: 2, name: "节点 ID 优先的任务" },
    ],
  };
  assert.deepEqual(taskRowsForStartedStages(withHistoricalTasks).map((task) => [task.id, task.taskIndex, task.stage]), [
    [20, 0, "未指定节点"],
    [21, 1, "开发"],
    [23, 3, "开发"],
  ]);
  assert.deepEqual(taskRowsForStartedStages({ ...withHistoricalTasks, currentStageId: null, stageIndex: 0 }).map((task) => task.id), [20]);
  assert.equal(taskRowsForStartedStages({ ...withHistoricalTasks, stages: [], stageIndex: -1 }).length, 4);
});

test("task view badges use the current filtered task count", () => {
  const tabs = tasks.match(/<div v-if="dataReady" class="pd-task-view-tabs"[\s\S]*?<\/div>/)?.[0] || "";

  assert.match(tasks, /const taskRows = computed\(\(\) => state\.value\.projects\.flatMap\(taskRowsForStartedStages\)\)/);
  assert.match(tasks, /const visibleTaskCount = computed\(\(\) => filteredTasks\.value\.length\)/);
  assert.equal((tabs.match(/\{\{ visibleTaskCount \}\}/g) || []).length, 2);
  assert.doesNotMatch(tabs, /taskRows\.length|departmentCount/);
});

test("task group counts and empty state use the same filtered task collection", () => {
  assert.match(tasks, /const items = filteredTasks\.value\.filter\(\(task\) => taskTimeBucket\(task\) === label\)/);
  assert.match(tasks, /filteredTasks\.value\.forEach\(\(task\) => \{/);
  assert.match(tasks, /openCount: items\.filter\(\(task\) => !completed\(task\)\)\.length/);

  assert.match(tasks, /v-if="dataReady && \(view !== 'department' \|\| departmentDirectoryReady\) && !filteredTasks\.length"/);
  assert.match(tasks, /归集项目当前及已完成节点任务/);
});

test("task groups keep their content height inside the vertical scroll viewport", () => {
  assert.match(
    tasks,
    /\.pd-task-owner-list \{[^}]*grid-auto-rows: max-content;[^}]*overflow: auto;/,
  );
  assert.match(groupStyles, /\.pd-task-owner-group \{[^}]*overflow: hidden;/);
  assert.match(tasks, /<style scoped src="\.\/task-group-styles\.css">/);
});

test("task groups preserve the existing nested collapse state and persistence", () => {
  assert.match(tasks, /const TASK_GROUP_COLLAPSE_STORAGE_KEY = "mj-dev-management\.task-group-collapse\.v1"/);
  assert.match(tasks, /const collapsedGroups = reactive\(loadTaskGroupCollapseState\(\)\)/);
  assert.match(tasks, /window\.localStorage\.setItem\(TASK_GROUP_COLLAPSE_STORAGE_KEY, JSON\.stringify\(\{ \.\.\.collapsedGroups \}\)\)/);



  assert.doesNotMatch(taskTable, /collapsedGroups|toggleGroup|localStorage/);
});

test("standalone task tables match project task columns without ordering controls", () => {
  assert.match(taskTable, /<table class="pd-task-table">/);
  assert.match(
    taskTable,
    /任务标题<\/th>[\s\S]*任务详情<\/th>[\s\S]*进展情况<\/th>[\s\S]*负责人<\/th>[\s\S]*截止日期<\/th>[\s\S]*状态<\/th>[\s\S]*风险<\/th>[\s\S]*完成日期<\/th>[\s\S]*操作<\/th>[\s\S]*所属项目阶段<\/th>/,
  );
  assert.match(taskTable, /class="pd-task-check"/);
  assert.match(taskTable, /v-if="!task\.fixed && canManageTask\(task\)"[\s\S]*class="pd-task-title-trigger"/);
  assert.doesNotMatch(taskTable, /pd-task-name-input/);
  assert.match(taskTable, /class="pd-task-detail-trigger"/);
  assert.match(taskTable, /class="pd-task-detail-trigger pd-task-progress-trigger"/);
  assert.match(taskTable, /<ProductDatePicker/);
  assert.match(taskTable, /<span v-if="task\.fixed" class="pd-task-required">必做<\/span>/);
  assert.match(taskTable, /formatDate\(task\.completedAt\) \|\| "—"/);
  for (const source of [tasks, taskTable]) {
    assert.doesNotMatch(source, /GripVertical|draggable|dragstart|dragover|drop=|reorder/i);
  }
});

test("project stage column opens the project detail drawer in every task view", () => {
  assert.match(taskTable, /"open-project"/);
  assert.match(taskTable, /class="pd-task-project-link"\s+aria-haspopup="dialog"\s+:aria-label="`查看项目详情：\$\{task\.projectName\}，\$\{task\.stage\}`"\s+@click="emit\('open-project', task, \$event\.currentTarget\)"/);
  assert.match(taskTable, /<span class="pd-task-project-name">\{\{ task\.projectName \}\}<\/span>\s*<span class="pd-task-project-meta">\{\{ task\.stage \}\} · \{\{ task\.projectType \}\}<\/span>/);
  assert.doesNotMatch(taskTable, /emit\('open-detail', task, \$event\.currentTarget\).*task\.projectName/);
  assert.match(taskTable, /\.pd-task-project-link:focus-visible \{ outline: 2px solid #60a5fa;/);

  assert.match(tasks, /<ProjectsBoard\s+v-if="detailProjectId && active"[\s\S]*?:detail-only="true"[\s\S]*?:detail-stage-id="detailStageId"[\s\S]*?:shared-state="projectDetailState"[\s\S]*?@close-detail="closeProjectDetails"/);
  assert.match(tasks, /projectDetailState\.value = \{ projects: \[scheduleDetailSnapshot\(project\)\], requirements: \[\] \}/);
  assert.match(tasks, /hasPendingChanges: \(\) => saving\.value \|\| inlineSavingFieldKeys\.size \|\| taskDraftDirty\.value \|\| Boolean\(projectDetailRef\.value\?\.hasPendingChanges\?\.\(\)\)/);
  assert.match(tasks, /if \(detailProjectId\.value && projectDetailRef\.value\?\.hasPendingChanges\?\.\(\)\) \{/);
  assert.match(tasks, /watch\(\(\) => props\.active, \(active\) => \{[\s\S]*?detailProjectId\.value = ""/);
  assert.match(tasks, /async function closeProjectDetails\(\{ resume = true \} = \{\}\) \{[\s\S]*?trigger\?\.isConnected[\s\S]*?loadData\(\{ background: true \}\)/);
});

test("task titles use an accessible dialog trigger and keep fixed tasks read only", () => {
  assert.match(taskTable, /class="pd-task-title-trigger"[\s\S]*aria-haspopup="dialog"[\s\S]*aria-keyshortcuts="Enter Space"/);
  assert.match(taskTable, /@pointerdown="rememberTitlePointer"/);
  assert.match(taskTable, /@click="openTitleFromClick\(task, \$event\)"/);
  assert.match(taskTable, /@dblclick\.prevent="openTitleFromDoubleClick\(task, \$event\)"/);
  assert.match(taskTable, /function openTitleFromClick[\s\S]*event\?\.detail === 0 \|\| \(pointerType && pointerType !== "mouse"\)/);
  assert.match(taskTable, /<strong v-else :class="\{ done: completed\(task\) \}">\{\{ task\.name \}\}<\/strong>/);

  assert.match(tasks, /function canEditTaskTitle\(task\) \{[\s\S]*!task\.fixed && canManageTask\(task\)/);
  assert.match(tasks, /taskModalMode\.value = \["title", "progress"\]\.includes\(mode\) \? mode : "detail"/);
  assert.match(tasks, /v-if="taskModalMode === 'title'" ref="taskTitleInputRef"[\s\S]*maxlength="255"[\s\S]*@keydown="handleTaskTitleKeydown"/);
  assert.match(tasks, /if \(taskModalMode\.value === "title"\) \{[\s\S]*if \(!nextName\)[\s\S]*updateTaskTitle\([\s\S]*任务标题已保存/);
  assert.match(taskTable, /\.pd-task-title-trigger \{[^}]*height: 30px;[^}]*border: 1px solid #c7d2dc;[^}]*border-radius: 6px;[^}]*background: #fff;[^}]*padding: 0 8px;/);
  assert.match(taskTable, /\.pd-task-title-trigger:not\(:disabled\):hover \{ border-color: #a9c2ff; background: #f8fbff; color: #1f57c9; \}/);
  assert.match(taskTable, /\.pd-task-title-trigger:focus-visible \{ border-color: #246bfe; outline: 0; box-shadow: 0 0 0 3px rgb\(36 107 254 \/ 12%\); \}/);
});
