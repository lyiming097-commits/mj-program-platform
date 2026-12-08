import assert from "node:assert/strict";
import test from "node:test";
import { buildTaskDepartmentIndex } from "./task-departments.js";
import { buildTaskDepartmentOwnerOptions, resolveTaskDepartmentPeople } from "./task-department-owners.js";
import { countTaskFilterOptions, createTaskFilterMatcher } from "./task-filter-counts.js";

const index = buildTaskDepartmentIndex([{ deptId: 1, name: "总部", children: [
  { deptId: 2, name: "研发部", children: [{ deptId: 3, name: "电子组" }] },
  { deptId: 4, name: "电子组" }, { deptId: 5, name: "无任务部门" },
] }]);
const employees = [
  { userId: "a", name: "同名", departments: [{ deptId: 3 }, { deptId: 4 }, { deptId: 3 }] },
  { userId: "b", name: "同名", departments: [{ deptId: 4 }] },
  { userId: "idle", name: "无任务", departments: [{ deptId: 5 }] },
];
const task = (id, values) => ({ id, name: "开发任务", owner: "同名", projectName: "项目", stage: "开发", status: "未开始", risk: "正常", assigneeUserId: "a", ...values });
const tasks = [
  task(1), task(2, { status: "进行中", risk: "高风险" }),
  task(3, { status: "提前完成", completedAt: "2026-10-14" }),
  task(4, { status: "延期完成", completedAt: "2026-09-01", assigneeUserId: "b" }),
  task(5, { assigneeUserId: "external:guest", owner: "客户" }),
  task(6, { assigneeUserId: "departed" }), task(7, { assigneeUserId: "" }),
];
const workflow = { completedStatus: "完成", completedStatuses: ["完成", "提前完成", "延期完成"] };
const baseFilters = { owner: "全部", status: "全部", risk: "全部", search: "", hideOldCompleted: false };
function context(filters, departments = [], people = []) {
  const byId = new Map(employees.map((employee) => [employee.userId, employee]));
  return {
    workflow, now: new Date("2026-10-14T12:00:00Z"),
    matchesOwner: departments.length || people.length
      ? (row) => Boolean(resolveTaskDepartmentPeople(row, byId, index, departments, people))
      : (row) => filters.owner === "全部" || `owner:${row.assigneeUserId}` === filters.owner,
    ownerId: (row) => row.assigneeUserId,
    departmentOwners: buildTaskDepartmentOwnerOptions(employees, tasks, index),
    departmentIndex: index,
  };
}

test("each facet counts other applied filters and ignores only its own selection", () => {
  const filters = { ...baseFilters, owner: "owner:a", status: "进行中", risk: "正常" };
  const counts = countTaskFilterOptions(tasks, filters, context(filters));
  assert.equal(counts.statuses.get("全部"), 2);
  assert.equal(counts.statuses.get("未开始"), 1);
  assert.equal(counts.statuses.get("完成"), 1);
  assert.equal(counts.risks.get("全部"), 1);
  assert.equal(counts.risks.get("高风险"), 1);
  assert.equal(counts.owners.get("全部"), 0);
  assert.deepEqual(tasks.filter(createTaskFilterMatcher(filters, context(filters))), []);
});

test("department counts include descendants and count a multi-department task once per scope", () => {
  const counts = countTaskFilterOptions(tasks, baseFilters, context(baseFilters));
  assert.equal(counts.departments.get("dept:1"), 4); // not 3 + 4
  assert.equal(counts.departments.get("dept:2"), 3);
  assert.equal(counts.departments.get("dept:3"), 3);
  assert.equal(counts.departments.get("dept:4"), 4);
  assert.equal(counts.departments.get("dept:5") || 0, 0);
  assert.equal(counts.people.get("a"), 3);
  assert.equal(counts.people.get("b"), 1);
  assert.equal(counts.people.get("idle") || 0, 0);
});

test("external, historical and name-only owners use virtual departments without guessing by name", () => {
  const counts = countTaskFilterOptions(tasks, baseFilters, context(baseFilters));
  assert.equal(counts.departments.get("virtual:external"), 1);
  assert.equal(counts.departments.get("virtual:unassigned"), 2);
  assert.equal(counts.people.get("departed"), 1);
  assert.equal(counts.people.has(""), false);
  assert.equal(counts.owners.get("全部"), 7);
});

test("combined department and person selection constrains status and risk but not organization badges", () => {
  const ctx = context(baseFilters, ["dept:3"], ["b"]);
  assert.equal(tasks.filter(createTaskFilterMatcher(baseFilters, ctx)).length, 4);
  const counts = countTaskFilterOptions(tasks, baseFilters, ctx);
  assert.equal(counts.statuses.get("全部"), 4);
  assert.equal(counts.risks.get("全部"), 4);
  assert.equal(counts.departments.get("virtual:external"), 1);
  assert.equal(counts.people.get("b"), 1);
});

test("completion variants aggregate under completed and respect hiding old completions", () => {
  const filters = { ...baseFilters, status: "完成", hideOldCompleted: true };
  const ctx = context(filters);
  assert.deepEqual(tasks.filter(createTaskFilterMatcher(filters, ctx)).map((row) => row.id), [3]);
  const counts = countTaskFilterOptions(tasks, filters, ctx);
  assert.equal(counts.statuses.get("全部"), 6);
  assert.equal(counts.statuses.get("完成"), 1);
  assert.equal(counts.statuses.get("提前完成"), 1);
  assert.equal(counts.statuses.get("延期完成") || 0, 0);
  assert.equal(counts.owners.get("全部"), 1);
  assert.equal(counts.people.get("b") || 0, 0);
});

test("multiple status selections match any selected workflow state and completed aggregates variants", () => {
  const filters = { ...baseFilters, status: ["未开始", "完成"] };
  const ctx = context(filters);
  assert.deepEqual(tasks.filter(createTaskFilterMatcher(filters, ctx)).map((row) => row.id), [1, 3, 4, 5, 6, 7]);

  filters.status = ["进行中", "待评审"];
  assert.deepEqual(tasks.filter(createTaskFilterMatcher(filters, ctx)).map((row) => row.id), [2]);

  filters.status = ["提前完成"];
  assert.deepEqual(tasks.filter(createTaskFilterMatcher(filters, ctx)).map((row) => row.id), [3]);

  filters.status = [];
  assert.deepEqual(tasks.filter(createTaskFilterMatcher(filters, ctx)), []);
});

test("keyword matching applies to all facets and empty results retain zero totals", () => {
  const filters = { ...baseFilters, search: "  客户  " };
  const counts = countTaskFilterOptions(tasks, filters, context(filters));
  assert.equal(counts.owners.get("全部"), 1);
  assert.equal(counts.departments.get("virtual:external"), 1);
  filters.search = "没有匹配任务";
  const empty = countTaskFilterOptions(tasks, filters, context(filters));
  assert.equal(empty.statuses.get("全部"), 0);
  assert.equal(empty.owners.get("全部"), 0);
  assert.equal(empty.risks.get("全部"), 0);
  assert.equal(empty.departments.size, 0);
});
