import assert from "node:assert/strict";
import test from "node:test";
import { flattenApplicationDepartments, orderApplicationDepartmentItems } from "./taskDepartmentOrder.js";

const departments = [
  { id: "1", name: "产品部", sortOrder: 2 },
  { id: "9", name: "质量部", sortOrder: 0 },
  { id: "3", name: "业务部", sortOrder: 1 },
];
const ids = rows => rows.map(row => row.id);

test("application settings order wins over IDs, names and personal canvas positions", () => {
  assert.deepEqual(ids(flattenApplicationDepartments(departments)), ["9", "3", "1"]);
  const visible = [{ id: "1", sortOrder: 0 }, { id: "9", sortOrder: 7 }, { id: "legacy" }];
  assert.deepEqual(ids(orderApplicationDepartmentItems(visible, departments)), ["9", "1", "legacy"]);
  assert.deepEqual(ids(departments), ["1", "9", "3"]);
  assert.deepEqual(ids(visible), ["1", "9", "legacy"]);
  const changed = departments.map(row => ({ ...row, sortOrder: 2 - row.sortOrder }));
  assert.deepEqual(ids(orderApplicationDepartmentItems(visible, changed)), ["1", "9", "legacy"]);
});

test("legacy hierarchy is flattened without merging members and follows global order", () => {
  const rows = flattenApplicationDepartments([
    { id: "parent", children: [{ id: "later", sortOrder: 2 }, { id: "first", sortOrder: 1 }] },
    { id: "other" },
  ]);
  assert.deepEqual(ids(rows), ["parent", "other", "first", "later"]);
  assert.ok(rows.every(row => row.parentId === "" && row.depth === 0 && row.children.length === 0));
  assert.deepEqual(ids(orderApplicationDepartmentItems([{ id: "old-b" }, { id: "old-a" }], departments)), ["old-b", "old-a"]);
});

test("repeated departments are listed once without modifying the input", () => {
  const member = { id: "a" };
  const first = { id: "1", members: [member], children: [{ id: "2", parentId: "1" }] };
  const rows = flattenApplicationDepartments([first, first.children[0]]);
  assert.deepEqual(ids(rows), ["1", "2"]);
  assert.deepEqual(rows[0].members, [member]);
  assert.equal(rows[1].members, undefined);
  assert.equal(first.children[0].parentId, "1");
});
