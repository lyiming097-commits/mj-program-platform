import assert from "node:assert/strict";
import test from "node:test";
import { planTreeDropOrder, resolveTreeDrop, supportsRelativeTreeDrop } from "./taskTreeDrop.js";
import { departmentLayoutDrop } from "./taskDepartmentHierarchy.js";

const node = (id) => ({ id: `task:${id}`, kind: "task", treeScope: "department", treeDepartmentId: "1", children: [] });
const department = (id, extra = {}) => ({ id: `department-projection:${id}`, kind: "map", fixedRoot: true,
  virtual: true, departmentGroup: true, canMoveDepartment: true, treeScope: "department", treeDepartmentId: id,
  layoutVersion: 1, children: [], ...extra });

test("ordinary nodes go inside department roots while only departments can reorder at forest level", () => {
  const a = department("1"), b = department("2"), task = node("10");
  const forest = { id: "forest", virtual: true, children: [a, b] };
  const nodes = new Map([a, b, task, forest].map(item => [item.id, item]));
  const parents = new Map([[a.id, forest.id], [b.id, forest.id], [task.id, a.id]]);
  const resolve = id => nodes.get(id);
  assert.equal(resolveTreeDrop(task, a, parents, resolve).state, "valid");
  assert.equal(resolveTreeDrop(task, b, parents, resolve).state, "valid");
  for (const placement of ["before", "after"]) {
    assert.equal(resolveTreeDrop(task, b, parents, resolve, placement).state, "invalid");
    assert.equal(departmentLayoutDrop(a, b, parents, placement, resolve).state, "valid");
  }
  assert.equal(departmentLayoutDrop(a, b, parents, "inside", resolve).state, "invalid");
  assert.equal(supportsRelativeTreeDrop(b), true);
  assert.equal(supportsRelativeTreeDrop({ kind: "map", fixedRoot: true }), false);
});

test("mixed sibling moves reindex both containers and keep selected nodes as a block", () => {
  const a = node("1"), b = node("2"), oldDepartment = department("2", { layoutIndex: 2 });
  const oldParent = node("100"); oldParent.children = [a, b, oldDepartment];
  const nextDepartment = department("3"), anchor = node("3");
  const nextParent = node("200"); nextParent.children = [nextDepartment, anchor];
  const plan = planTreeDropOrder([a, b], nextDepartment, nextParent, () => oldParent, "before");
  assert.deepEqual(plan.siblings.map((item) => item.id), [a.id, b.id, nextDepartment.id, anchor.id]);
  assert.deepEqual(plan.departmentPositions.map(({ id, layoutIndex }) => [id, layoutIndex]), [["3", 2], ["2", 0]]);
  assert.equal(plan.anchor, anchor);
  assert.equal(plan.placement, "before");
});

test("copy inserts before an existing source neighbor without changing its old container", () => {
  const source = node("1"), peer = department("2");
  const parent = department("1", { children: [peer, source] });
  const plan = planTreeDropOrder([source], peer, parent, () => parent, "after", "copy");
  assert.equal(plan.anchor, source, "the original occurrence remains a valid copy anchor");
  assert.equal(plan.placement, "before");
  assert.deepEqual(plan.siblings.map((item) => item.id), [peer.id, source.id, source.id]);
  const external = planTreeDropOrder([{ id: "task:external" }], peer, parent, () => null, "before", "copy");
  assert.deepEqual(external.departmentPositions.map(({ id, layoutIndex }) => [id, layoutIndex]), [["2", 1]]);
});

test("dropping back onto a department appends ordinary nodes after its displayed children", () => {
  const a = node("1"), b = node("2"), peer = department("2", { layoutIndex: 1 });
  const root = department("1", { children: [a, peer, b] });
  const plan = planTreeDropOrder([a], root, root, () => root, "inside");
  assert.deepEqual(plan.siblings.map((item) => item.id), [peer.id, b.id, a.id]);
  assert.equal(plan.placement, "inside");
  assert.equal(plan.anchor, null);
  assert.equal(plan.departmentPositions[0].layoutIndex, 0);
});

test("fixed work modules never become saved sibling anchors or department layout indexes", () => {
  const a = node("1"), b = node("2"), peer = department("2", { layoutIndex: 1 });
  const hub = { id: "department-work:1:hub", kind: "map", dailyWorkGroup: true, fixedRoot: true };
  const root = department("1", { children: [hub, a, peer, b] });
  const plan = planTreeDropOrder([b], a, root, () => root, "before");
  assert.deepEqual(plan.siblings.map(node => node.id), [b.id, a.id, peer.id]);
  assert.equal(plan.anchor.id, a.id);
  assert.equal(plan.departmentPositions[0].layoutIndex, 2);
});
