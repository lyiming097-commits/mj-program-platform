import assert from "node:assert/strict";
import { test } from "node:test";
import { flattenExpenseDepartments } from "./expenseAttribution.js";
import { accountingDepartmentFor, accountingDepartmentLabel, expenseOwnershipLabel, expenseOwnershipValue, defaultExpenseBearer, expenseDepartmentAllocations, selectExpenseOwnership, selectDepartmentBearers, selectAccountingDepartments, selectExpenseOwnershipPeople, selectedAccountingDepartments, expenseOwnershipError, syncFullExpenseBearer, accountingBearersLabel, accountingDepartmentCompatibilityError } from "./accountingDepartment.js";

import { approvalFieldPayload } from "./approvalItemFields.js";

const departments = flattenExpenseDepartments([
  { deptId: "own", name: "产品部", managerUserIds: ["one"] },
  { deptId: "other", name: "研发部", pinyin: "yanfabu", pinyinInitials: "yfb", managerUserIds: ["two"], children: [{ deptId: "child", name: "研发二组" }] },
]);
const employees = [{ id: "one", name: "主管甲" }, { id: "two", name: "主管乙" }];

test("ownership selects people, derives unique departments and keeps amounts attached to their original person", () => {
  const people = [{ id: "one", name: "甲", departmentId: "own" }, { id: "two", name: "乙", departmentId: "own" },
    { id: "three", name: "丙", departmentId: "other" }];
  const item = { expenseAttribution: "department", amount: 100, invoiceAmount: 120, accountingSubject: "原科目", category: "原类型",
    accountingDepartment: { departments: [{ id: "own", name: "产品部" }], bearers: [{ id: "one", name: "甲", departmentId: "own", amount: 0 }] } };
  selectExpenseOwnershipPeople(item, ["one", "two", "three"], departments, people);
  assert.equal(expenseOwnershipLabel(item), "产品部\n研发部");
  assert.deepEqual(item.accountingDepartment.bearers.map(p => [p.id, p.amount]), [["one", 0], ["two", null], ["three", null]]);
  assert.deepEqual(approvalFieldPayload(item, "accountingDepartment"), { expenseAttribution: "department",
    departments: [{ id: "own" }, { id: "other" }], bearerIds: ["one", "two", "three"] });
  selectExpenseOwnershipPeople(item, ["two"], departments, people);
  assert.equal(expenseOwnershipLabel(item), "产品部");
  selectExpenseOwnershipPeople(item, [], departments, people);
  assert.deepEqual(item.accountingDepartment, { departments: [], bearers: [] });
  assert.deepEqual({ ...item, accountingDepartment: null }, { expenseAttribution: "department", amount: 100,
    invoiceAmount: 120, accountingSubject: "原科目", category: "原类型", accountingDepartment: null });
});

test("ownership rejects new unavailable people and upgrades legacy department selections", () => {
  const teams = [{ id: "own", name: "产品部" }, { id: "off", name: "停用部", expenseEnabled: false }];
  const people = [{ id: "one", name: "甲", departmentId: "own" }, { id: "off", name: "停用", departmentId: "off" }];
  const item = { expenseAttribution: "after_sales", accountingDepartment: { id: "own", name: "产品部", bearers: [{ id: "one", name: "甲", amount: 20 }] } };
  const before = structuredClone(item);
  for (const ids of [["unknown"], ["off"]]) {
    selectExpenseOwnershipPeople(item, ids, teams, people);
    assert.deepEqual(item, before);
  }
  selectExpenseOwnershipPeople(item, ["one"], teams, people);
  assert.equal(item.expenseAttribution, "department");
  assert.equal(expenseOwnershipLabel(item), "产品部");
  assert.equal(item.accountingDepartment.bearers[0].amount, 20);
});

test("department and project ownership only select the type and clear obsolete associations", () => {
  const item = { expenseAttribution: "project", projectId: "project-1", projectName: "项目", projectBearers: employees };
  selectExpenseOwnership(item, "department");
  assert.equal(expenseOwnershipLabel(item), "");
  assert.equal(expenseOwnershipValue(item), "department");
  assert.equal(item.accountingDepartment, null);
  assert.equal(item.projectId, "");
  assert.deepEqual(item.projectBearers, []);
  item.accountingDepartment = { bearers: [{ id: "two", name: "主管乙", departmentName: "研发部", amount: 12 }] };
  assert.match(accountingBearersLabel(item), /^主管乙.*12/);
  assert.doesNotMatch(accountingBearersLabel(item), /研发部/);
  selectExpenseOwnership(item, "project");
  assert.equal(expenseOwnershipLabel(item), "项目费用");
  assert.equal(item.accountingDepartment, null);
  assert.equal(item.projectId, "", "selecting the type leaves project selection to the engineering field");
});

test("legacy and removed departments display without mutating stored items", () => {
  const item = { expenseAttribution: "department" };
  assert.equal(accountingDepartmentFor(item, departments, employees, "产品部", "own").id, "own");
  assert.equal(item.accountingDepartment, undefined);
  item.accountingDepartment = { id: "removed", name: "历史部门", managerName: "历史主管" };
  assert.equal(accountingDepartmentLabel(accountingDepartmentFor(item, departments, employees)), "历史部门 · 承担人：历史主管");
});

test("older backends cannot silently discard per-person department allocations", () => {
  const item = { id: "line", expenseAttribution: "department", accountingDepartment: { id: "other" } };
  assert.match(accountingDepartmentCompatibilityError([item], [], 0), /配套后端/);
  assert.equal(accountingDepartmentCompatibilityError([item], [], 1), "");
  assert.equal(accountingDepartmentCompatibilityError([item], [structuredClone(item)], 0), "");
  item.accountingDepartment = { bearers: [{ id: "two", name: "主管乙", departmentName: "研发部" }] };
  assert.match(accountingDepartmentCompatibilityError([item], [], 2), /配套后端/);
  assert.equal(accountingDepartmentCompatibilityError([item], [], 3), "");
});

test("legacy after-sales rows without a selected department stay unassigned", () => {
  const item = { expenseAttribution: "after_sales", accountingDepartment: null };
  const blank = accountingDepartmentFor(item, departments, employees, "产品部", "own");
  assert.equal(blank, null);
  assert.equal(expenseOwnershipLabel(item), "");
  assert.equal(accountingDepartmentLabel(blank, item.expenseAttribution), "");
  assert.equal(accountingDepartmentFor(item, [...departments, { id: "sales", name: "售后部" }], employees), null);

  item.accountingDepartment = { id: "other", name: "研发部" };
  assert.equal(expenseOwnershipLabel(item), "研发部");
  selectExpenseOwnership(item, "department");
  assert.equal(item.expenseAttribution, "department");
  assert.equal(item.accountingDepartment.id, "other");
});

test("department expenses default to the applicant's supervisor and track the full amount", () => {
  const manager = defaultExpenseBearer(departments, [
    { id: "one", name: "主管甲", departmentId: "own" },
    { id: "two", name: "主管乙", departmentId: "other" },
  ], "child");
  const item = { amount: 28, expenseAttribution: "" };
  selectExpenseOwnership(item, "department", manager);
  assert.deepEqual(item.accountingDepartment.bearers, [
    { id: "two", name: "主管乙", departmentId: "other", departmentName: "研发部", amount: 28 },
  ]);
  item.amount = 35;
  syncFullExpenseBearer(item, 28);
  assert.equal(item.accountingDepartment.bearers[0].amount, 35);
  item.accountingDepartment.bearers[0].amount = 12;
  item.amount = 40;
  syncFullExpenseBearer(item, 35);
  selectExpenseOwnership(item, "department", manager);
  assert.equal(item.accountingDepartment.bearers[0].amount, 12);
});

test("selecting department scopes retains matching bearers and sends only the field being edited", () => {
  const first = { id: "one", name: "主管甲", departmentId: "own", departmentName: "产品部", amount: 16 };
  const second = { id: "two", name: "主管乙", departmentId: "other", departmentName: "研发部", amount: 12 };
  const item = { expenseAttribution: "department", amount: 28, accountingDepartment: { bearers: [first, second] } };
  assert.deepEqual(selectedAccountingDepartments(item).map(row => row.id), ["own", "other"]);
  selectAccountingDepartments(item, departments.slice(0, 2));
  assert.equal(expenseOwnershipLabel(item), "产品部\n研发部");
  assert.equal(accountingBearersLabel(item), "主管甲 ¥16.00、主管乙 ¥12.00");
  assert.deepEqual(approvalFieldPayload(item, "accountingDepartment"), {
    expenseAttribution: "department", departments: [{ id: "own" }, { id: "other" }], bearerIds: ["one", "two"],
  });
  assert.deepEqual(approvalFieldPayload(item, "accountingBearers", item), {
    accountingDepartment: { bearers: [first, second] },
  });
  selectAccountingDepartments(item, [departments[1]], first);
  assert.deepEqual(item.accountingDepartment.bearers, [{ ...second, amount: 28 }]);
  assert.match(accountingDepartmentCompatibilityError([item], [], 3), /多选归属部门/);
  selectAccountingDepartments(item, [], first);
  assert.deepEqual(item.accountingDepartment.bearers, []);
  assert.match(expenseOwnershipError(item, 1), /请选择归属部门|选择归属部门/);
});


test("bearer department changes are explicitly scoped and same-department edits stay compatible", async () => {
  const { bearerDepartmentsChanged } = await import("./approvalItemFields.js");
  const row = { expenseAttribution: "department", amount: 12, accountingDepartment: {
    id: "own", name: "产品部", bearers: [{ id: "one", name: "甲", amount: 12 }] } };
  const old = structuredClone(row);
  selectAccountingDepartments(row, [departments[0]], null, employees);
  assert.equal(bearerDepartmentsChanged(row, old), false);
  assert.equal(approvalFieldPayload(row, "accountingBearers", old).accountingDepartment.departments, undefined);
  selectAccountingDepartments(row, [departments[1]], null, employees);
  assert.equal(bearerDepartmentsChanged(row, old), true);
  assert.deepEqual(approvalFieldPayload(row, "accountingBearers", old), {
    accountingDepartment: { departments: [{ id: "other" }], bearers: [] },
  });
});

test("department bearer multiselect retains other groups and amounts, and removing a department removes all its people", async () => {
  const { selectDepartmentBearers } = await import("./accountingDepartment.js");
  const directory = [{ id: "one", name: "甲", departmentId: "own" }, { id: "two", name: "乙", departmentId: "own" },
    { id: "three", name: "丙", departmentId: "other" }];
  const row = { expenseAttribution: "department", amount: 100, accountingSubject: "科目", category: "类型",
    accountingDepartment: { departments: departments.slice(0, 2).map(({id,name})=>({id,name})),
      bearers: [{ id: "one", name: "甲", departmentId: "own", departmentName: "产品部", amount: 0 }] } };
  selectDepartmentBearers(row, "own", ["one", "two"], departments, directory);
  assert.equal(row.accountingDepartment.departments.length, 2);
  assert.deepEqual(row.accountingDepartment.bearers.map(p=>[p.id,p.amount]), [["one",0],["two",null]]);
  row.accountingDepartment.bearers[1].amount = 60;
  selectDepartmentBearers(row, "other", ["three"], departments, directory);
  row.accountingDepartment.bearers[2].amount = 40;
  selectDepartmentBearers(row, "own", ["two"], departments, directory);
  assert.deepEqual(row.accountingDepartment.bearers.map(p=>[p.id,p.amount]), [["two",60],["three",40]]);
  const prior = structuredClone(row);
  selectDepartmentBearers(row, "own", ["three"], departments, directory);
  selectDepartmentBearers(row, "own", ["unknown"], departments, directory);
  assert.deepEqual(row, prior);
  selectAccountingDepartments(row, [departments[1]], null, directory);
  assert.deepEqual(row.accountingDepartment.bearers.map(p=>[p.id,p.amount]), [["three",100]]);
  assert.equal(row.accountingSubject, "科目"); assert.equal(row.category, "类型"); assert.equal(row.amount,100);
});

test("a sole selected bearer takes the full amount, follows reimbursement changes and keeps intentional unchanged inputs", () => {
  const directory = [{ id: "one", name: "甲", departmentId: "own" }, { id: "two", name: "乙", departmentId: "other" }];
  for (const amount of [0, "0.30", "123.45", "9999999999.99"]) {
    const row = { expenseAttribution: "department", amount };
    selectExpenseOwnershipPeople(row, ["one"], departments, directory);
    assert.equal(row.accountingDepartment.bearers[0].amount, Number(amount));
    assert.equal(expenseOwnershipError(row, 1), "");
    row.amount = 200;
    syncFullExpenseBearer(row, amount);
    assert.equal(row.accountingDepartment.bearers[0].amount, 200);
    selectExpenseOwnershipPeople(row, ["one", "two"], departments, directory);
    assert.deepEqual(row.accountingDepartment.bearers.map(person => person.amount), [null, null]);
    row.accountingDepartment.bearers[0].amount = 80;
    row.accountingDepartment.bearers[1].amount = 120;
    selectExpenseOwnershipPeople(row, ["two"], departments, directory);
    assert.equal(row.accountingDepartment.bearers[0].amount, 200);
    row.accountingDepartment.bearers[0].amount = 30;
    selectExpenseOwnershipPeople(row, ["two"], departments, directory);
    assert.equal(row.accountingDepartment.bearers[0].amount, 30);
    selectExpenseOwnershipPeople(row, ["one"], departments, directory);
    assert.equal(row.accountingDepartment.bearers[0].amount, 200);
  }
  const invalid = { expenseAttribution: "department", amount: "0.001" };
  selectExpenseOwnershipPeople(invalid, ["one"], departments, directory);
  assert.equal(invalid.accountingDepartment.bearers[0].amount, null);
  invalid.amount = 123.45;
  syncFullExpenseBearer(invalid, "");
  assert.equal(invalid.accountingDepartment.bearers[0].amount, 123.45);
});

test("multiple bearers clear the sole full default without filling or overwriting manual allocations", () => {
  const directory = ["one", "two", "three"].map(id => ({ id, name: id, departmentId: "own" }));
  for (const select of [
    (row, ids) => selectExpenseOwnershipPeople(row, ids, departments, directory),
    (row, ids) => selectDepartmentBearers(row, "own", ids, departments, directory),
  ]) {
    for (const amount of [0, "0.30", "123.45"]) {
      const row = { expenseAttribution: "department", amount,
        accountingDepartment: { departments: [departments[0]], bearers: [] } };
      const amounts = () => row.accountingDepartment.bearers.map(person => person.amount);
      select(row, ["one", "two"]);
      assert.deepEqual(amounts(), [null, null]);
      select(row, ["one"]);
      assert.deepEqual(amounts(), [Number(amount)]);
      select(row, ["one", "two"]);
      assert.deepEqual(amounts(), [null, null]);
      row.amount = 200;
      syncFullExpenseBearer(row, amount);
      assert.deepEqual(amounts(), [null, null]);
      row.accountingDepartment.bearers[0].amount = 80;
      row.accountingDepartment.bearers[1].amount = 120;
      select(row, ["one", "two", "three"]);
      assert.deepEqual(amounts(), [80, 120, null]);
      select(row, ["one"]);
      assert.deepEqual(amounts(), [200]);
      row.accountingDepartment.bearers[0].amount = 50;
      select(row, ["one", "two"]);
      assert.deepEqual(amounts(), [50, null]);
    }
  }
});

test("allocation rows match bearers to their department regardless of roster order", () => {
  const item = { expenseAttribution: "department", accountingDepartment: {
    departments: [{ id: "own", name: "产品部" }, { id: "other", name: "研发部" }, { id: "empty", name: "业务部" }],
    bearers: [
      { id: "b", name: "乙", departmentId: "other", amount: 30 },
      { id: "a", name: "甲", departmentId: "own", amount: 10 },
      { id: "c", name: "丙", amount: 20 },
      { id: "old", name: "历史承担人", amount: 5 },
    ],
  } };
  assert.deepEqual(expenseDepartmentAllocations(item, [{ id: "c", departmentId: "own" }]), [
    { id: "own", name: "产品部", bearers: ["甲 ¥10.00", "丙 ¥20.00"] },
    { id: "other", name: "研发部", bearers: ["乙 ¥30.00"] },
    { id: "empty", name: "业务部", bearers: [] },
    { id: "", name: "未匹配部门", bearers: ["历史承担人 ¥5.00"] },
  ]);
  assert.deepEqual(expenseDepartmentAllocations({ ...item, expenseAttribution: "project" }), []);
});
