import assert from "node:assert/strict";
import test from "node:test";
import { buildDepartmentHierarchy, departmentLayoutDrop, departmentRootOrder } from "./taskDepartmentHierarchy.js";

const group = (id, extra = {}) => ({ id: `department-projection:${id}`, treeDepartmentId: id,
  treeScope: "department", kind: "map", fixedRoot: true, virtual: true, departmentGroup: true,
  canMoveDepartment: true, children: [], ...extra });

test("departments stay independent fixed roots despite organization ancestry and legacy anchors", () => {
  const task = { id: "task:10", treeDepartmentId: "1", canEditTask: false, children: [] };
  const groups = [group("2", { layoutParentNodeId: "10", canCreateTask: false }),
    group("1", { children: [task], layoutParentDepartmentId: "2" })];
  const before = structuredClone(groups);
  const roots = buildDepartmentHierarchy(groups, [{ id: "1" }, { id: "2", parentId: "1" }]);
  assert.deepEqual(roots.map(row => row.treeDepartmentId), ["2", "1"]);
  assert.deepEqual(roots[1].children, [task]);
  assert.equal(roots[0].fixedRoot, true);
  assert.equal(roots[0].canCreateTask, false);
  assert.equal(roots[0].layoutParentNodeId, "");
  assert.deepEqual(groups, before);
  roots[1].children.push({ id: "hub" });
  assert.deepEqual(groups, before, "adding a displayed work hub never mutates stored content");
});

test("hiding one department does not hide independent former children", () => {
  const groups = [group("1", { hidden: true, children: [{ id: "task:10" }] }),
    group("2", { layoutParentNodeId: "10", children: [{ id: "task:20" }] })];
  const roots = buildDepartmentHierarchy(groups, [{ id: "1" }, { id: "2", parentId: "1" }]);
  assert.deepEqual(roots.map(row => row.treeDepartmentId), ["2"]);
  assert.equal(roots[0].children[0].id, "task:20");
});

test("root drag permits all department peers but rejects nesting and ordinary-node targets", () => {
  const a = group("1"), b = group("2"), task = { id: "task:10", treeScope: "department" };
  const parents = new Map([[a.id, "forest"], [b.id, "forest"], [task.id, a.id]]);
  for (const placement of ["before", "after"]) {
    assert.equal(departmentLayoutDrop(a, b, parents, placement).state, "valid");
    assert.equal(departmentLayoutDrop(a, task, parents, placement).state, "invalid");
    assert.equal(departmentLayoutDrop(a, a, parents, placement).state, "invalid");
    assert.equal(departmentLayoutDrop({ ...a, canMoveDepartment: false }, b, parents, placement).state, "invalid");
  }
  assert.equal(departmentLayoutDrop(a, b, parents, "inside").state, "invalid");
});

test("drag reorders visible roots and preserves hidden slots and per-user visibility", () => {
  const items = ["1", "hidden", "2", "3"].map((id, sortOrder) => ({ id, sortOrder, hidden: id === "hidden" }));
  const before = structuredClone(items);
  const after = departmentRootOrder(items, ["1", "2", "3"], "3", "1", "before");
  assert.deepEqual(after.map(row => row.id), ["3", "hidden", "1", "2"]);
  assert.equal(after[1].hidden, true);
  assert.deepEqual(items, before);
  assert.equal(departmentRootOrder(items, ["1", "2", "3"], "3", "missing", "before"), null);
});
