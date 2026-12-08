import assert from "node:assert/strict";
import { test } from "node:test";
import { expenseAmountCents, expenseBearerAllocationError, expenseBearerSelectionError, expenseOwnershipError } from "./accountingDepartment.js";

const item = (amount = "0.30", first = "0.10", second = "0.20") => ({
  expenseAttribution: "department", amount, accountingDepartment: {
    departments: [{ id: "a", name: "产品部" }, { id: "b", name: "研发部" }],
    bearers: [{ id: "one", name: "甲", departmentId: "a", amount: first }, { id: "two", name: "乙", departmentId: "b", amount: second }],
  },
});

test("ownership roster can be selected before allocations while submit still requires amounts", () => {
  const row = item(100, null, null);
  assert.equal(expenseBearerSelectionError(row), "");
  assert.match(expenseOwnershipError(row, 1), /有效承担金额/);
  row.accountingDepartment.bearers.pop();
  assert.match(expenseBearerSelectionError(row), /请为研发部选择/);
});

test("allocation equality is exact in cents including zero and maximum values", () => {
  for (const row of [item(), item(0, 0, 0), item("9999999999.99", "9999999999.98", "0.01")]) {
    assert.equal(expenseBearerAllocationError(row), "");
    assert.equal(expenseOwnershipError(row, 2), "");
  }
  assert.equal(expenseAmountCents("0.10"), 10);
});

test("under/over allocations show the difference and submission line without changing inputs", () => {
  const row = item(100, 40, 50), before = structuredClone(row);
  assert.match(expenseBearerAllocationError(row), /还差 ¥10.00/);
  assert.match(expenseOwnershipError(row, 3), /第 3 条费用.*必须等于报销金额/);
  assert.deepEqual(row, before);
  assert.match(expenseBearerAllocationError(item(100, 60, 50)), /超出 ¥10.00/);
});

test("each selected department needs a bearer and people cannot escape the selected scope", () => {
  const row = item();
  row.accountingDepartment.bearers[1].departmentId = "a";
  assert.match(expenseBearerAllocationError(row), /请为研发部选择/);
  row.accountingDepartment.departments = [{ id: "a", name: "产品部" }];
  row.accountingDepartment.bearers[1].departmentId = "outside";
  assert.match(expenseBearerAllocationError(row), /属于所选归属部门/);
  row.accountingDepartment.departments = [];
  assert.match(expenseBearerAllocationError(row), /选择归属部门/);
});

test("blank, negative, nonfinite, boolean and fractional-cent amounts are rejected", () => {
  for (const value of [null, undefined, "", true, -1, "0.001", NaN, Infinity, "99999999999.99"]) {
    assert.equal(expenseAmountCents(value), null, String(value));
    const row = item(10, 0, 0);
    row.accountingDepartment.bearers[0].amount = value;
    assert.match(expenseBearerAllocationError(row), /有效承担金额/);
  }
});

test("legacy department amounts are checked while project configured bearers retain their contract", () => {
  const legacy = item(100, 40, 50);
  delete legacy.accountingDepartment.departments;
  assert.match(expenseBearerAllocationError(legacy), /还差/);
  assert.equal(expenseBearerAllocationError({ expenseAttribution: "project", amount: 100, projectBearers: [{ id: "one" }] }), "");
});
