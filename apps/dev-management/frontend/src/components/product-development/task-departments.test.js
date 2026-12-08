import assert from "node:assert/strict";
import test from "node:test";
import { buildTaskDepartmentIndex, normalizedDepartmentSelection, toggleDepartmentSelection, inheritedDepartmentSelection, resolveTaskDepartment } from "./task-departments.js";

const index = buildTaskDepartmentIndex([
  { deptId: 1, name: "总部", children: [
    { deptId: 2, name: "研发", children: [{ deptId: 3, name: "一组" }] },
    { deptId: 4, name: "销售", children: [{ deptId: 5, name: "一组" }] },
    { deptId: 6, name: "无任务部门" },
  ] },
]);
const people = new Map([
  ["multi", { departments: [{ deptId: 5 }, { deptId: 3 }, { deptId: 2 }] }],
  ["unassigned", { departments: [{ deptId: 999 }] }],
]);
const resolve = (id, selected) => resolveTaskDepartment({ assigneeUserId: id }, people, index, selected)?.value;

test("stable IDs and directory order use short duplicate-name labels while retaining full paths", () => {
  assert.deepEqual(index.rows.map((row) => row.id), ["1", "2", "3", "4", "5", "6"]);
  assert.equal(index.byValue.get("dept:3").label, "一组（研发）");
  assert.equal(index.byValue.get("dept:3").path, "总部 / 研发 / 一组");
  assert.equal(index.byValue.get("dept:5").label, "一组（销售）");
  assert.equal(index.byValue.get("dept:6").label, "无任务部门");
  assert.deepEqual(index.byValue.get("dept:1").children, ["dept:2", "dept:4", "dept:6"]);
});

test("duplicate names add the shortest ancestor context needed, then fall back to stable IDs", () => {
  const nested = buildTaskDepartmentIndex([{ deptId: 1, name: "公司", children: [
    { deptId: 2, name: "生产一部", children: [{ deptId: 4, name: "装配车间", children: [{ deptId: 6, name: "电子组" }] }] },
    { deptId: 3, name: "生产二部", children: [{ deptId: 5, name: "装配车间", children: [{ deptId: 7, name: "电子组" }] }] },
    { deptId: 8, name: "部门", children: [{ deptId: 9, name: "电子组" }, { deptId: 10, name: "电子组" }] },
  ] }]);

  assert.equal(nested.byValue.get("dept:6").label, "电子组（生产一部 / 装配车间）");
  assert.equal(nested.byValue.get("dept:7").label, "电子组（生产二部 / 装配车间）");
  assert.equal(nested.byValue.get("dept:9").label, "电子组（部门 · 9）");
  assert.equal(nested.byValue.get("dept:10").label, "电子组（部门 · 10）");
  assert.equal(nested.byValue.get("dept:9").label.includes("公司 /"), false);
});
test("parent selection removes redundant descendants, preserves unrelated and invalid scopes", () => {
  assert.deepEqual(normalizedDepartmentSelection(["dept:3", "dept:2", "dept:5", "dept:999", "dept:5"], index), ["dept:2", "dept:5", "dept:999"]);
  assert.deepEqual(toggleDepartmentSelection("dept:1", ["dept:3", "virtual:external"], index), ["virtual:external", "dept:1"]);
  assert.equal(inheritedDepartmentSelection("dept:3", ["dept:1"], index), true);
  assert.deepEqual(toggleDepartmentSelection("dept:3", ["dept:1"], index), ["dept:1"]);
  assert.deepEqual(toggleDepartmentSelection("dept:1", ["dept:1", "virtual:external"], index), ["virtual:external"]);
});
test("all defaults to first valid direct membership, not ancestor or name", () => {
  assert.equal(resolve("multi", []), "dept:5");
  assert.equal(resolveTaskDepartment({ owner: "multi" }, people, index, [])?.value, "virtual:unassigned");
});
test("recursive scopes and multiple departments resolve each task once in membership order", () => {
  assert.equal(resolve("multi", ["dept:2"]), "dept:3");
  assert.equal(resolve("multi", ["dept:1", "dept:2"]), "dept:5");
  assert.equal(resolve("multi", ["dept:2", "dept:4"]), "dept:5");
  assert.equal(resolve("multi", ["dept:6"]), undefined);
});
test("external, unknown/departed owners and unassigned use explicit virtual scopes", () => {
  assert.equal(resolve("external:old", []), "virtual:external");
  assert.equal(resolve("old", []), "virtual:unassigned");
  assert.equal(resolve("unassigned", ["virtual:unassigned"]), "virtual:unassigned");
  assert.equal(resolve("external:old", ["dept:1"]), undefined);
  assert.equal(resolve("old", ["virtual:external"]), undefined);
});
test("expired selections never silently become all departments", () => {
  assert.equal(resolve("multi", ["dept:999"]), undefined);
  assert.equal(resolve("old", ["dept:999"]), undefined);
  assert.equal(resolve("multi", ["dept:999", "dept:2"]), "dept:3");
});
