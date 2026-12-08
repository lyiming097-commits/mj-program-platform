import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { businessPersonName, isExternalPersonId } from "./business-person.js";
import { buildTaskEmployeeIndex } from "../components/product-development/task-loading.js";

test("external labels preserve raw names, suffix historical IDs, and never infer external identity from a name", () => {
  assert.equal(businessPersonName("external:1", "张三"), "张三（外）");
  assert.equal(businessPersonName("external:1", "张三（外）"), "张三（外）");
  assert.equal(businessPersonName("internal", "张三"), "张三");
  assert.equal(businessPersonName("", ""), "未指定");
  assert.equal(isExternalPersonId("external:1"), true);
  const employees = [{ userId: "internal", name: "同名" }, { userId: "external:1", name: "同名", isExternal: true }, { userId: "external:2", name: "仅外部", isExternal: true }];
  const index = buildTaskEmployeeIndex(employees, []);
  assert.equal(index.selectValue("", "同名"), "internal");
  assert.equal(index.selectValue("", "仅外部"), "snapshot:仅外部");
  assert.equal(index.optionsFor("external:deleted", "历史人员")[0].label, "历史人员（外）");
});

test("business directories opt in without changing account directories; personnel is lazy, permission checked and navigation protected", () => {
  const directory = readFileSync(new URL("./useDevManagementDirectories.js", import.meta.url), "utf8");
  const api = readFileSync(new URL("../api/dev-management.js", import.meta.url), "utf8");
  const app = readFileSync(new URL("../App.vue", import.meta.url), "utf8");
  assert.match(directory, /listEmployeeDirectory\(\{ includeExternal: true, includeDepartments, purpose \}\)/);
  assert.match(directory, /generation !== employeeGeneration/);
  assert.match(api, /listEmployeeDirectory\(\{ includeExternal = false, includeDepartments = false, purpose = "" \}/);
  assert.match(app, /PERSONNEL_MANAGE/);
  assert.match(app, /canManagePersonnel.value/);
  assert.match(app, /if \(currentPage.value === "personnel"\) return personnelRef.value/);
  const tasks = readFileSync(new URL("../components/product-development/TasksBoard.vue", import.meta.url), "utf8");
  assert.match(tasks, /departmentIndex\.value/);
  assert.match(tasks, /return taskOwnerUserId\(task\) \|\| taskOwnerName\(task\)/);
});
