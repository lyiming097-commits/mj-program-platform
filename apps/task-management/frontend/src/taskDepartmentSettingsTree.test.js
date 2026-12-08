import assert from "node:assert/strict";
import test from "node:test";
import { departmentSettingsRows } from "./taskDepartmentSettingsTree.js";
const departments = [{ id: "parent" }, { id: "child", parentId: "parent" }, { id: "other" }];
const items = ["child", "other", "parent"].map((id, sortOrder) => ({ id, sortOrder, hidden: id === "other" }));
const ids = rows => rows.map(row => row.id);

test("settings follow the application directory order regardless of canvas order or visibility", () => {
  assert.deepEqual(ids(departmentSettingsRows(items, departments)), ["parent", "child", "other"]);
  assert.deepEqual(ids(departmentSettingsRows(items.map(row => ({ ...row, hidden: !row.hidden })), departments)), ["parent", "child", "other"]);
  assert.deepEqual(ids(items), ["child", "other", "parent"], "display order never mutates canvas preferences");
});
test("search shows only matching departments without adding their ancestors", () => {
  assert.deepEqual(ids(departmentSettingsRows(items, departments, new Set(["child"]))), ["child"]);
});
