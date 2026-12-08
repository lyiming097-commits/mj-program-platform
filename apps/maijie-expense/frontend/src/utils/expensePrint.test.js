import assert from "node:assert/strict";
import test from "node:test";
import { expensePrintFiles, printableApprovalHistory, printExpenseAllocations, printExpenseTypeTotals, expenseTaxPrintFiles, groupExpensePrintItems } from "./expensePrint.js";

test("print scopes isolate invoices from supporting documents without changing saved attachments", () => {
  const invoice = { name: "电子发票.pdf" }, supplement = { name: "证明.png" }, route = { name: "历史路线.png" };
  const item = { receiptFiles: [invoice], supplementFiles: [supplement], routeFiles: [route] };
  const before = structuredClone(item);
  assert.deepEqual(expensePrintFiles(item, "document"), []);
  assert.deepEqual(expensePrintFiles(item, "invoices"), [invoice]);
  assert.deepEqual(expensePrintFiles(item, "all"), [invoice, supplement, route]);
  assert.deepEqual(expensePrintFiles(item), [invoice, supplement, route]);
  assert.deepEqual(expensePrintFiles(), []);
  assert.deepEqual(expensePrintFiles({}, "invoices"), []);
  assert.throws(() => expensePrintFiles(item, "invalid"), RangeError);
  assert.deepEqual(item, before);
});

test("print preserves workflow decisions and opinions while omitting current and legacy edit events", () => {
  const approve = { action: "approve", type: "通过", text: "修改后符合要求，同意", time: "2026-11-24T02:00:00Z" };
  const submit = { action: "submit", type: "提交", time: "2026-11-24T01:00:00Z" };
  const payment = { action: "approve", role: "付款确认", type: "通过", time: "2026-11-24T03:00:00Z" };
  const input = [approve, { action: "edit_item" }, { action: "edit_basic" },
    { type: "修改费用" }, { type: "修改基本信息" }, { type: "修改报销基本信息" }, { type: "修改报销" },
    payment, submit, { action: "return" }, { action: "withdraw" }, { action: "add_approver" }];
  const before = structuredClone(input);
  const result = printableApprovalHistory(input);
  assert.deepEqual(result.slice(-3), [submit, approve, payment]);
  assert.deepEqual(result.slice(0, 3).map(row => row.action), ["return", "withdraw", "add_approver"]);
  assert.deepEqual(input, before);
  assert.deepEqual(printableApprovalHistory(), []);
});

const people = [
  { id: "one", name: "张三", departmentName: "产品部" },
  { id: "two", name: "李四", departmentName: "业务组" },
  { id: "three", name: "王五", departmentName: "研发部" },
];
const expense = (amount, bearers) => ({ amount, expenseAttribution: "department", accountingDepartment: { bearers } });
const centsTotal = rows => rows.reduce((total, row) => total + Math.round(row.amount * 100), 0);

test("one person's individual and shared expenses merge across departments, projects and legacy attribution", () => {
  const input = { items: [expense(891.04, [people[0]]), expense(105.80, [people[1]]),
    expense(269.73, [{ ...people[0], amount: 89.91 }, { ...people[1], amount: 89.91 }, { ...people[2], amount: 89.91 }]),
    { amount: 303.73, expenseAttribution: "project", projectId: "p", projectName: "工程项目",
      projectBearers: [{ ...people[0], amount: 200 }, { ...people[2], amount: 103.73 }] },
    { ...expense(0.10, [people[0]]), expenseAttribution: "after_sales" }, expense(0.20, [people[0]])] };
  const before = structuredClone(input), rows = printExpenseAllocations(input);
  assert.deepEqual(rows.map(({ label, amount }) => ({ label, amount })), [
    { label: "产品部 · 承担人：张三", amount: 1181.25 },
    { label: "业务组 · 承担人：李四", amount: 195.71 },
    { label: "研发部 · 承担人：王五", amount: 193.64 },
  ]);
  assert.equal(centsTotal(rows), 157060);
  assert.deepEqual(input, before);
});

test("blank shares divide equally with deterministic cent remainders, independent of selection order", () => {
  const rows = printExpenseAllocations({ items: [expense(100, people)] });
  assert.equal(rows.length, 3);
  assert.deepEqual(rows.map(row => row.amount).sort((a, b) => a - b), [33.33, 33.33, 33.34]);
  assert.equal(centsTotal(rows), 10000);
  assert.deepEqual(printExpenseAllocations({ items: [expense(100, [...people].reverse())] }), rows);
  assert.deepEqual(printExpenseAllocations({ items: [expense(0.01, people)] }).map(row => row.amount), [0.01, 0, 0]);
});

test("entered shares are preserved, zero is explicit, and only unfilled shares divide the remainder", () => {
  const roster = [{ ...people[0], amount: 40 }, { ...people[1], amount: "" }, { ...people[2], amount: null }];
  const rows = printExpenseAllocations({ items: [expense(100.01, roster)] });
  assert.equal(rows.find(row => row.label.includes("张三")).amount, 40);
  assert.deepEqual(rows.filter(row => !row.label.includes("张三")).map(row => row.amount).sort(), [30, 30.01]);
  assert.equal(centsTotal(rows), 10001);
  const zero = printExpenseAllocations({ items: [expense(90, [{ ...people[0], amount: 0 }, people[1]])] });
  assert.deepEqual(zero.map(row => row.amount), [0, 90]);
});

test("a single bearer carries the actual reimbursement even when the historical allocation snapshot is stale", () => {
  const item = expense(37, [{ ...people[0], amount: 337 }]), before = structuredClone(item);
  assert.equal(printExpenseAllocations({ items: [item] })[0].amount, 37);
  assert.deepEqual(item, before);
});

test("same employee IDs merge across saved department snapshots while same-name employees stay separate", () => {
  const rows = printExpenseAllocations({ items: [expense(10, [people[0]]),
    expense(20, [{ ...people[0], departmentName: "研发部" }]),
    expense(30, [{ ...people[0], id: "another-person" }])] });
  assert.equal(rows.length, 2);
  assert.equal(rows[0].amount, 30);
  assert.equal(rows[0].label, "产品部 · 研发部 · 承担人：张三");
  assert.notEqual(rows[0].key, rows[1].key);
});

test("duplicate bearer snapshots are counted once and missing ownership never inherits header or manager", () => {
  const rows = printExpenseAllocations({ bearer: "旧承担人", bearerDepartment: "旧部门", items: [
    expense(10, [people[0], people[0]]),
    { amount: 20, accountingDepartment: { managerName: "部门负责人" } },
    { amount: 30, expenseAttribution: "after_sales" },
  ] });
  assert.deepEqual(rows.map(row => row.amount), [10, 50]);
  assert.equal(rows[1].label, "未分配金额");
  assert.deepEqual(printExpenseAllocations(), []);
});

test("fully entered underallocation is disclosed, while excessive or invalid shared amounts cannot print misleading totals", () => {
  const rows = printExpenseAllocations({ items: [expense(100, people.slice(0, 2).map(person => ({ ...person, amount: 30 })))] });
  assert.equal(rows.at(-1).label, "未分配金额");
  assert.equal(rows.at(-1).amount, 40);
  assert.equal(centsTotal(rows), 10000);
  assert.throws(() => printExpenseAllocations({ items: [expense(100, people.slice(0, 2).map(person => ({ ...person, amount: 60 })))] }), /合计超过报销金额/);
  for (const amount of [-1, "invalid", Infinity]) assert.throws(() => printExpenseAllocations({ items: [expense(100, [{ ...people[0], amount }, people[1]])] }), /承担金额无效/);
});

test("type summaries merge different dates and matters with exact counts, reimbursement and deductible tax totals", () => {
  const items = [
    { category: "网络费+通讯费用", date: "2026-10-10", matterGroupId: "a", amount: 100.10, invoiceAmount: 200, deductibleTax: 6.01 },
    { category: "住宿", date: "2026-10-20", amount: 50, deductibleTax: 0 },
    { category: "网络费+通讯费用", date: "2026-10-30", matterGroupId: "b", amount: 100.20, deductibleTax: 6.02 },
    { amount: 0 },
  ];
  const before = structuredClone(items);
  assert.deepEqual(printExpenseTypeTotals(items), [
    { category: "网络费+通讯费用", count: 2, amount: 200.30, deductibleTax: 12.03 },
    { category: "住宿", count: 1, amount: 50, deductibleTax: 0 },
    { category: "未填写费用类型", count: 1, amount: 0, deductibleTax: 0 },
  ]);
  assert.deepEqual(printExpenseTypeTotals(), []);
  assert.deepEqual(items, before);
});

test("only positive deductible tax repeats original invoices, preserving all three print scopes", () => {
  const item = { deductibleTax: 6.69, receiptFiles: [{ id: 1, name: "专票.pdf" }, { id: 2, name: "票据.png" }],
    supplementFiles: [{ id: 3, name: "证明.png" }], routeFiles: [{ id: 4, name: "路线.png" }] };
  const before = structuredClone(item);
  assert.deepEqual(expenseTaxPrintFiles(item, "document"), []);
  assert.deepEqual(expenseTaxPrintFiles(item, "all"), item.receiptFiles);
  assert.deepEqual(expenseTaxPrintFiles(item, "invoices"), item.receiptFiles);
  for (const deductibleTax of [0, null, undefined, -1]) assert.deepEqual(expenseTaxPrintFiles({ ...item, deductibleTax }), []);
  assert.deepEqual(expenseTaxPrintFiles(), []);
  assert.deepEqual(item, before);
});

test("invoice groups match summary order, retain original row numbers and preserve saved item order", () => {
  const items = [{ category: "住宿" }, { category: "飞机" }, { category: "住宿" }, {}, { category: "飞机" }, { category: "" }];
  const before = structuredClone(items);
  const groups = groupExpensePrintItems(items);
  assert.deepEqual(groups.map(group => group.category), printExpenseTypeTotals(items).map(row => row.category));
  assert.deepEqual(groups.map(group => group.entries.map(entry => entry.index)), [[0, 2], [1, 4], [3, 5]]);
  assert.equal(groups[0].entries[1].item, items[2]);
  assert.deepEqual(items, before);
  assert.deepEqual(groupExpensePrintItems(), []);
});
