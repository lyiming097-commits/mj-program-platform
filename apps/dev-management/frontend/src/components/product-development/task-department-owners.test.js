import assert from "node:assert/strict";
import test from "node:test";
import { matchesDirectorySearchKeyword } from "../../../../../../packages/platform-ui/src/directory-search.js";
import { buildTaskDepartmentIndex } from "./task-departments.js";
import { buildTaskDepartmentOwnerOptions, departmentCoversOwner, normalizeDepartmentPeopleSelection, preserveSelectedDepartmentOwners, resolveTaskDepartmentPeople, taskMatchesDepartmentOwners } from "./task-department-owners.js";

const index = buildTaskDepartmentIndex([{ deptId: 1, name: "总部", children: [
  { deptId: 2, name: "研发", children: [{ deptId: 3, name: "一组" }] },
  { deptId: 4, name: "销售" },
] }]);
const employees = [
  { userId: "a", name: "张工", pinyin: "zhanggong", pinyinInitials: "zg", departments: [{ deptId: 3 }, { deptId: 4 }] },
  { userId: "b", name: "张工", departments: [{ deptId: 4 }] },
  { userId: "no-task", name: "无任务同事", departments: [{ deptId: 2 }] },
  { userId: "external:1", name: "外部联系人", isExternal: true },
  { userId: "unassigned", name: "无部门同事" },
];
const tasks = [
  { assigneeUserId: "a", owner: "旧名字" },
  { assigneeUserId: "departed", owner: "历史负责人" },
  { assigneeUserId: "departed", owner: "历史负责人重复任务" },
  { assigneeUserId: "external:old", owner: "历史外部人员" },
  { assigneeUserId: "", owner: "张工" },
];
const options = (departments = [], people = employees, rows = tasks) => buildTaskDepartmentOwnerOptions(people, rows, index, departments);
const ids = (rows) => rows.map((row) => row.value).sort();

test("department owner candidates include descendants and staff without tasks, with no duplicate multi-department people", () => {
  assert.deepEqual(ids(options(["dept:2"])), ["a", "no-task"]);
  assert.deepEqual(ids(options(["dept:4"])), ["a", "b"]);
  assert.deepEqual(ids(options(["dept:2", "dept:4"])), ["a", "b", "no-task"]);
  assert.deepEqual(ids(options([], [...employees, employees[0]])), ["a", "b", "departed", "external:1", "external:old", "no-task", "unassigned"]);
  assert.equal(options(["dept:999"]).length, 0);
});

test("same names use short direct-department labels and stable IDs while retaining full-path search", () => {
  const rows = options();
  assert.equal(rows.find((row) => row.value === "a").label, "张工（一组、销售 · a）");
  assert.equal(rows.find((row) => row.value === "b").label, "张工（销售 · b）");
  assert.equal(rows.find((row) => row.value === "no-task").label, "无任务同事");
  assert.equal(rows.find((row) => row.value === "a").label.includes("旧名字"), false);
  assert.equal(options(["dept:2"]).find((row) => row.value === "a").label, rows.find((row) => row.value === "a").label);
  assert.equal(rows.find((row) => row.value === "a").label.includes("总部 /"), false);
});

test("virtual departments include current and historical people without guessing name-only assignments", () => {
  assert.deepEqual(ids(options(["virtual:external"])), ["external:1", "external:old"]);
  assert.deepEqual(ids(options(["virtual:unassigned"])), ["departed", "unassigned"]);
  assert.equal(options().find((row) => row.value === "departed").label, "历史负责人（历史负责人）");
  assert.equal(options().find((row) => row.value === "external:old").label, "历史外部人员（外）（历史负责人）");
  assert.equal(options().some((row) => row.value.startsWith("snapshot:")), false);
});

test("directory search supports names, IDs and normalized full and initial pinyin", () => {
  const row = options().find((entry) => entry.value === "a");
  for (const query of ["张工", "a", "Zhang-Gong", "zhang gong", "zg", "总部 / 研发 / 一组"]) {
    assert.equal(matchesDirectorySearchKeyword(query, row.directorySearch), true, query);
  }
  assert.equal(matchesDirectorySearchKeyword("李工", row.directorySearch), false);
});

test("owner matching is exact-ID union within the department result, never a name fallback", () => {
  assert.equal(taskMatchesDepartmentOwners({ assigneeUserId: "a" }, []), true);
  assert.equal(taskMatchesDepartmentOwners({ assigneeUserId: "a" }, ["b", "a"]), true);
  assert.equal(taskMatchesDepartmentOwners({ assigneeUserId: "b", owner: "张工" }, ["a"]), false);
  assert.equal(taskMatchesDepartmentOwners({ assigneeUserId: "", owner: "张工" }, ["a"]), false);
  assert.equal(taskMatchesDepartmentOwners({ assigneeUserId: " a " }, ["a"]), true);
});

test("directory changes preserve stale IDs and snapshots as removable options, not an all-owner selection", () => {
  const labels = new Map([["a", "张工"], ["departed", "历史负责人"]]);
  const rows = preserveSelectedDepartmentOwners(options(["dept:4"]), ["a", "departed", "missing", "missing"], labels);
  assert.equal(rows.filter((row) => row.value === "a").length, 1);
  assert.equal(rows.filter((row) => row.value === "missing").length, 1);
  assert.match(rows.find((row) => row.value === "departed").label, /历史负责人.*已失效.*可移除/);
  assert.equal(rows.find((row) => row.value === "departed").disabled, undefined);
  assert.deepEqual(preserveSelectedDepartmentOwners([], [], labels), []);
  assert.equal(taskMatchesDepartmentOwners({ assigneeUserId: "a" }, ["missing"]), false);
});

test("organization tree places people under all direct departments, with virtual scopes for historical and external owners", () => {
  const rows = options();
  assert.deepEqual(rows.find((row) => row.value === "a").departmentValues, ["dept:3", "dept:4"]);
  assert.deepEqual(rows.find((row) => row.value === "departed").departmentValues, ["virtual:unassigned"]);
  assert.deepEqual(rows.find((row) => row.value === "external:1").departmentValues, ["virtual:external"]);
  assert.equal(departmentCoversOwner(rows.find((row) => row.value === "a"), ["dept:2"], index), true);
  assert.deepEqual(normalizeDepartmentPeopleSelection(["dept:3", "dept:2"], ["a", "b", "b", "missing"], index, rows), {
    departments: ["dept:2"], owners: ["b", "missing"],
  });
});

test("department and individual selections form a union, with strict IDs, deduplication and the existing membership grouping", () => {
  const byId = new Map(employees.map((person) => [person.userId, person]));
  const resolve = (id, departments, owners) => resolveTaskDepartmentPeople({ assigneeUserId: id }, byId, index, departments, owners)?.value;
  assert.equal(resolve("a", [], ["a"]), "dept:3");
  assert.equal(resolve("b", [], ["a"]), undefined);
  assert.equal(resolve("b", ["dept:2"], ["b"]), "dept:4");
  assert.equal(resolve("a", ["dept:4"], ["a"]), "dept:4");
  assert.equal(resolve("no-task", ["dept:2"], ["b"]), "dept:2");
  assert.equal(resolve("departed", [], ["departed"]), "virtual:unassigned");
  assert.equal(resolveTaskDepartmentPeople({ owner: "张工" }, byId, index, [], ["a"]), null);
  assert.equal(resolve("a", ["dept:999"], ["missing"]), undefined);
  assert.equal(resolve("a", [], []), "dept:3");
});
