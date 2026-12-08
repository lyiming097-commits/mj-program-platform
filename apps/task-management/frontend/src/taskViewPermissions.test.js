import assert from "node:assert/strict";
import test from "node:test";
import { compactDepartmentPermissions, permissionPickerOptions, permissionDepartmentMembers } from "./taskViewPermissions.js";

const options = [
  { value: "department:1", type: "department", label: "研发", members: [{ id: "a" }] },
  { value: "department:2", type: "department", label: "测试", parentId: "1", pinyinInitials: "cs", members: [{ id: "b" }] },
];
const rule = (scopeType, targetId, permissionLevel = "view") => ({ scopeType, targetId, permissionLevel });

test("legacy recursive rules normalize by department identity, preserving peer grants and separate levels", () => {
  assert.deepEqual(compactDepartmentPermissions([
    rule("departmentSub", "1"), rule("department", "1"), rule("department", "2"),
    rule("departmentSub", "1", "manage"), rule("employee", "a", "manage"), rule("excludedEmployee", "b"),
  ]), [rule("department", "1"), rule("department", "2"), rule("department", "1", "manage"),
    rule("employee", "a", "manage"), rule("excludedEmployee", "b")]);
});

test("application department choices never contain hierarchy or recursive controls", () => {
  const rows = permissionPickerOptions(options);
  assert.ok(rows.every(row => !row.parentId && !row.parentValue && !row.toggleLabel && !row.inherited && row.depth === 0));
  assert.equal(rows[1].pinyinInitials, "cs");
  assert.equal(rows[1].disabled, undefined);
  assert.equal(options[1].parentId, "1");
});

test("permission previews only include the selected department's members, including legacy grants", () => {
  assert.deepEqual(permissionDepartmentMembers(rule("departmentSub", "1"), options), [{ id: "a" }]);
  assert.deepEqual(permissionDepartmentMembers(rule("department", "2"), options), [{ id: "b" }]);
  assert.deepEqual(permissionDepartmentMembers(rule("department", "missing"), options), []);
});
