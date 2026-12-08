import assert from "node:assert/strict";
import { test } from "node:test";
import { financeReviewBearerTotals, financeReviewDateRange, financeReviewGroups, isFinanceSummary } from "./financeReviewGroups.js";

test("finance and payment use summaries only in their matching active states", () => {
  for (const [node,status] of [["finance","finance"],["finance-review","finance"],["payment","payment"]]) {
    assert.equal(isFinanceSummary({status,currentNodeId:node}), true);
    for (const locked of ["paid","completed","returned","draft"]) assert.equal(isFinanceSummary({status:locked,currentNodeId:node}),false);
  }
  for (const claim of [null, { status: "approving", currentNodeId: "department" },
    { status: "payment", currentNodeId: "finance-review" }, { status: "finance", currentNodeId: "payment" },
    { status: "finance", currentNode: "财务复审", currentNodeId: "custom" }]) assert.equal(isFinanceSummary(claim), false);
});

test("same category merges across matter groups, departments and former page boundaries without mutating invoices", () => {
  const entries = Array.from({ length: 43 }, (_, index) => ({ index, item: {
    id: String(index), category: index % 2 ? "打车" : "高铁票", matterGroupId: `m${index % 3}`,
    accountingDepartment: { id: String(index % 4) }, amount: "0.10", invoiceAmount: "0.20", deductibleTax: "0.01",
    amountWithoutTax: "0.19", receiptFiles: [{ id: index }],
  } }));
  const original = structuredClone(entries), groups = financeReviewGroups(entries);
  assert.equal(groups.length, 2);
  assert.equal(groups[0].entries.length, 22);
  assert.deepEqual(groups[0].totals, { amount: 2.2, net: 1.98, tax: 0.22, originalInvoiceAmount: 4.4 });
  assert.equal(groups[0].entries[21], entries[42]);
  assert.deepEqual(entries, original);
});

test("filtered totals use reviewer overrides, no-invoice rows do not become invoices, missing categories remain visible", () => {
  const entries = [{ index: 3, item: { id: "a", category: "", amount: 30, invoiceAmount: 100, amountWithoutTax: 90,
    deductibleTax: 10, approvalAmounts: { deductibleTax: 5 } } },
  { index: 8, item: { id: "b", amount: 20, invoiceAmount: 999, requiresInvoice: false, deductibleTax: 100 } }];
  const [group] = financeReviewGroups(entries);
  assert.equal(group.category, "未分类");
  assert.deepEqual(group.totals, { amount: 50, net: 45, tax: 5, originalInvoiceAmount: 100 });
  assert.equal(financeReviewGroups(entries.slice(1))[0].totals.amount, 20);
  assert.deepEqual(financeReviewGroups([]), []);
});

test("consumption range uses expense dates, preserves missing dates and ignores invoice dates", () => {
  const entries = [
    { item: { date: "2026-11-21", invoiceDate: "2026-01-01" } },
    { item: { date: "2026-10-14" } },
    { item: { date: "", invoiceDate: "2026-12-01" } },
  ];
  assert.deepEqual(financeReviewDateRange(entries), { label: "2026-10-14 ～ 2026-11-21", missing: 1 });
  assert.deepEqual(financeReviewDateRange(entries.slice(0, 1)), { label: "2026-11-21", missing: 0 });
  assert.deepEqual(financeReviewDateRange(entries.slice(2)), { label: "未填写", missing: 1 });
});

test("group file links include every original invoice and both proof attachment kinds", () => {
  const receiptA = { id: "a", url: "/a" }, receiptB = { id: "b", url: "/b" };
  const proof = { id: "p", url: "/p" }, route = { id: "r", url: "/r" };
  const entries = [
    { index: 2, item: { id: "1", category: "高铁票", receiptFiles: [receiptA], supplementFiles: [proof] } },
    { index: 5, item: { id: "2", category: "高铁票", receiptFiles: [receiptB], routeFiles: [route] } },
  ];
  const before = structuredClone(entries), [group] = financeReviewGroups(entries);
  assert.deepEqual(group.receipts, [receiptA, receiptB]);
  assert.deepEqual(group.attachments, [proof, route]);
  assert.equal(group.receipts[1], receiptB);
  assert.deepEqual(entries, before);
});

test("bearer totals merge cents by department and employee IDs, preserving namesakes and other departments", () => {
  const department = (id, name, people, amount) => ({ item: { category: "打车", expenseAttribution: "department", amount,
    invoiceAmount: 999, accountingDepartment: { departments: [{ id, name }], bearers: people } } });
  const entries = [
    department("d1", "产品部", [{ id: "a", name: "张明" }], "10.10"),
    department("d1", "产品部", [{ id: "a", name: "张明", amount: "10.10" }], "20.20"),
    department("d2", "售后部", [{ id: "a", name: "张明" }], "5.00"),
    department("d1", "产品部", [{ id: "b", name: "张明" }], "4.00"),
    { item: { category: "打车", amount: 30, expenseAttribution: "department", accountingDepartment: {
      departments: [{ id: "d1", name: "产品部" }, { id: "d2", name: "售后部" }],
      bearers: [{ id: "a", name: "张明", departmentId: "d1", amount: 10 }, { id: "b", name: "张明", departmentId: "d2", amount: 20 }],
    } } },
  ];
  const before = structuredClone(entries);
  const [group] = financeReviewGroups(entries, [{ id: "a", name: "张明", departmentId: "new", department: "调动后的部门" }]);
  assert.deepEqual(group.bearers.map(({ owner, name, amount, incomplete }) => [owner, name, amount, incomplete]), [
    ["产品部", "张明", 40.3, false], ["售后部", "张明", 5, false], ["产品部", "张明", 4, false], ["售后部", "张明", 20, false],
  ]);
  assert.equal(new Set(group.bearers.map(row => row.key)).size, 4);
  assert.equal(group.bearers.reduce((sum, row) => sum + Math.round(row.amount * 100), 0), 6930);
  assert.deepEqual(entries, before);
  assert.equal(financeReviewGroups(entries.slice(0, 2))[0].bearers[0].amount, 30.3);
});

test("project bearer totals preserve projects and use deterministic equal shares with exact remainders", () => {
  const project = (id, people, amount) => ({ item: { expenseAttribution: "project", projectId: id,
    projectName: "工程项目", projectBearers: people, amount } });
  const a = { id: "a", name: "王甲" }, b = { id: "b", name: "王乙" };
  const entries = [project("p1", [a, b], "0.05"), project("p1", [b, a], "0.05"), project("p2", [a, a], "0.07"),
    project("p1", [{ ...a, amount: "0.01" }, b], "0.05")];
  const before = structuredClone(entries);
  const rows = financeReviewBearerTotals(entries);
  assert.deepEqual(rows.map(({ owner, name, amount }) => [owner, name, amount]), [
    ["工程项目", "王甲", 0.07], ["工程项目", "王乙", 0.08], ["工程项目", "王甲", 0.07],
  ]);
  assert.equal(new Set(rows.map(row => row.key)).size, 3);
  assert.equal(rows.reduce((sum, row) => sum + Math.round(row.amount * 100), 0), 22);
  assert.deepEqual(entries, before);
});

test("missing department allocations stay pending and never inherit the claim applicant or manager", () => {
  const entries = [
    { item: { amount: 30, expenseAttribution: "department", accountingDepartment: { id: "d", name: "产品部", managerName: "经理",
      bearers: [{ id: "a", name: "甲", amount: 10 }, { id: "b", name: "乙" }] } } },
    { item: { amount: 20, expenseAttribution: "department", accountingDepartment: { id: "d", name: "产品部",
      bearers: [{ id: "a", name: "甲" }, { id: "b", name: "乙", amount: 0 }] } } },
    { item: { amount: 50, expenseAttribution: "project", projectId: "p", projectName: "设备项目", projectBearers: [] } },
  ];
  assert.deepEqual(financeReviewBearerTotals(entries).map(({ owner, name, amount, incomplete }) => [owner, name, amount, incomplete]), [
    ["产品部", "甲", 10, true], ["产品部", "乙", 0, true], ["设备项目", "未选择承担人", null, true],
  ]);
});

test("legacy department expenses and projects with the same labels stay distinct, with directory name fallback", () => {
  const entries = [
    { item: { expenseAttribution: "after_sales", amount: 10, accountingDepartment: { id: "same", name: "售后", bearers: [{ id: "a" }] } } },
    { item: { expenseAttribution: "project", amount: 20, projectId: "same", projectName: "售后", projectBearers: [{ id: "a" }] } },
  ];
  const rows = financeReviewBearerTotals(entries, [{ id: "a", name: "李明" }]);
  assert.deepEqual(rows.map(({ owner, name, amount }) => [owner, name, amount]), [["售后", "李明", 10], ["售后", "李明", 20]]);
  assert.notEqual(rows[0].key, rows[1].key);
});
