import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { groupTasksByProject } from "./task-project-groups.js";
import { taskRowsForStartedStages } from "./task-stage-visibility.js";

const projects = [
  { id: 1, name: "同名项目", currentStageId: 12, stages: [{ id: 11, name: "同名节点" }, { id: 12, name: "同名节点" }, { id: 13, name: "未来节点" }] },
  { id: 2, name: "同名项目", stages: [{ id: 21, name: "设计" }, { name: "历史节点" }] },
];
const options = { keyPrefix: "time:本周", completedStatus: "完成" };
const rows = [
  { id: 1, projectId: 2, stageId: 21, status: "进行中" },
  { id: 2, projectId: 1, stageId: 12, status: "完成" },
  { id: 3, projectId: 1, stageId: 11, status: "未开始" },
  { id: 4, projectId: 1, stageId: 11, status: "完成" },
];

test("project identity is independent of names; first occurrence and task order are preserved", () => {
  const grouped = groupTasksByProject(rows, projects, options);
  assert.deepEqual(grouped.map((group) => group.key), ["time:本周|project:2", "time:本周|project:1"]);
  assert.deepEqual(grouped.map((group) => group.items.length), [1, 3]);
  assert.deepEqual(grouped.map((group) => group.openCount), [1, 1]);
  assert.equal(grouped[0].label, grouped[1].label);
  assert.deepEqual(grouped.map((group) => group.sequenceNo), [1, 2]);
  assert.deepEqual(grouped[1].items.map((task) => task.id), [2, 3, 4]);
  assert.equal(grouped[1].items[1], rows[2]);
  assert.ok(grouped.every((group) => !("nodes" in group) && !("statuses" in group)));
});

test("tasks from different and unknown stages stay in one project without changing their row order", () => {
  const tasks = [
    { id: 1, projectId: 2, stageId: 999, stageIndex: -1 },
    { id: 2, projectId: 2, stageIndex: 1 },
    { id: 3, projectId: 2, stageId: 21, stageIndex: 1 },
    { id: 4, projectId: 2, stageIndex: -1 },
  ];
  const grouped = groupTasksByProject(tasks, projects, options);
  assert.equal(grouped.length, 1);
  assert.deepEqual(grouped[0].items.map((task) => task.id), [1, 2, 3, 4]);
  assert.deepEqual(grouped[0].items.map((task) => task.stageIndex), [-1, 1, 1, -1]);
});

test("each sibling project list numbers independently and keeps its original collapse keys", () => {
  const personal = groupTasksByProject(rows, projects, options);
  const department = groupTasksByProject(rows, projects, { ...options, keyPrefix: "department:产品部|owner:张工" });
  const direct = groupTasksByProject(rows.slice(1), projects, { ...options, keyPrefix: "department:产品部" });
  assert.notEqual(personal[1].key, department[1].key);
  assert.equal(department[1].key, "department:产品部|owner:张工|project:1");
  assert.deepEqual(department.map((group) => group.sequenceNo), [1, 2]);
  assert.equal(direct[0].sequenceNo, 1);
  assert.equal(direct[0].key, "department:产品部|project:1");
});

test("filtered tasks alone determine groups, consecutive numbers and totals", () => {
  const grouped = groupTasksByProject(rows.filter((task) => task.status === "完成"), projects, options);
  assert.equal(grouped.length, 1);
  assert.equal(grouped[0].items.length, 2);
  assert.equal(grouped[0].openCount, 0);
  assert.equal(grouped[0].sequenceNo, 1);
  assert.equal(grouped[0].key, "time:本周|project:1");
  assert.deepEqual(grouped[0].items.map((task) => task.id), [2, 4]);
  assert.deepEqual(groupTasksByProject([], projects, options), []);
  assert.equal(groupTasksByProject(rows.filter((task) => task.id === 1), projects, options)[0].items.length, 1);
});

test("grouping preserves current-stage visibility, future-stage hiding and original source indices", () => {
  const project = { ...projects[0], tasks: [
    { id: 100, stageId: 13, status: "完成" },
    { id: 101, stageId: 12, status: "未开始" },
    { id: 102, stageId: 11, status: "进行中" },
  ] };
  const grouped = groupTasksByProject(taskRowsForStartedStages(project), [project], options);
  assert.deepEqual(grouped[0].items.map((task) => [task.id, task.taskIndex]), [[101, 1], [102, 2]]);
});

test("project aggregation does not mutate task records, projects or either input array", () => {
  const frozenRows = Object.freeze(rows.map((task) => Object.freeze({ ...task })));
  const frozenProjects = Object.freeze(projects.map((project) => Object.freeze({ ...project })));
  const before = structuredClone({ rows: frozenRows, projects: frozenProjects });
  const grouped = groupTasksByProject(frozenRows, frozenProjects, options);
  assert.deepEqual({ rows: frozenRows, projects: frozenProjects }, before);
  assert.equal(grouped[1].items[0], frozenRows[1]);
});

test("desktop project panels show a numbered title and one task table without inner grouping", async () => {
  const component = await readFile(new URL("./TaskProjectGroups.vue", import.meta.url), "utf8");
  const styles = await readFile(new URL("./task-group-styles.css", import.meta.url), "utf8");
  assert.match(component, /<strong>{{ project\.sequenceNo }}\. {{ project\.label }}<\/strong>/);
  assert.match(component, /:aria-label="`\$\{captionPrefix\}，项目：\$\{project\.sequenceNo\}\. \$\{project\.label\}/);
  assert.match(component, /<TaskManagementTable v-if="!isCollapsed\(project\.key\)" v-bind="tableBindings" :tasks="project\.items"/);
  assert.doesNotMatch(component, /pd-task-node-group|pd-task-status-subgroup|project\.nodes|node\.statuses/);
  assert.match(styles, /\.pd-task-project-group > \.pd-task-owner-head,\s*\.pd-task-project-group > \.pd-task-owner-head:hover \{ background: transparent; \}/);
  assert.match(styles, /\.pd-task-department-group > \.pd-task-owner-head \{ background: #eef4ff; \}/);
});
