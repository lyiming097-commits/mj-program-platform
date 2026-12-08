import assert from "node:assert/strict";
import test from "node:test";
import { buildExpenseRanking, expenseCategoryColor } from "./expenseRanking.js";

const claims = [
  { applicantId: "a", applicant: "张三", department: "产品部", amount: 300,
    items: [{ category: "交通费", amount: 100, invoiceAmount: 500 }, { category: "住宿费", amount: 200 }] },
  { applicantId: "a", applicant: "张三", department: "产品部", amount: 50, items: [{ category: "交通费", amount: 50 }] },
  { applicantId: "b", applicant: "李四", department: "产品部", amount: 120, items: [{ category: "办公费", amount: 120 }] },
  { applicantId: "c", applicant: "王五", department: "市场部", amount: 80, items: [{ category: "住宿费", amount: 80 }] },
];

test("member ranking stacks expense amounts across claims and preserves totals and relative bar lengths", () => {
  const { rows } = buildExpenseRanking(claims.slice(0, 3), "department");
  assert.deepEqual(rows.map(({ label, amount, count }) => ({ label, amount, count })), [
    { label: "张三", amount: 350, count: 2 }, { label: "李四", amount: 120, count: 1 },
  ]);
  assert.equal(rows[0].percent, 100);
  assert.equal(rows[1].percent, 120 / 350 * 100);
  assert.deepEqual(rows[0].segments.map(({ name, amount }) => ({ name, amount })), [
    { name: "住宿费", amount: 200 }, { name: "交通费", amount: 150 },
  ]);
  assert.ok(Math.abs(rows[0].segments.reduce((sum, item) => sum + item.percent, 0) - 100) < 1e-8);
});

test("company ranking combines members of each department using consistent category colors", () => {
  const { rows, categories } = buildExpenseRanking(claims, "company");
  assert.deepEqual(rows.map(({ label, amount, count }) => ({ label, amount, count })), [
    { label: "产品部", amount: 470, count: 3 }, { label: "市场部", amount: 80, count: 1 },
  ]);
  for (const row of rows) {
    assert.equal(row.segments.reduce((sum, item) => sum + item.amount, 0), row.amount);
    for (const segment of row.segments) assert.equal(segment.color, expenseCategoryColor(segment.name));
  }
  for (const category of categories) {
    assert.equal(category.amount, rows.reduce((total, row) => total + (row.segments.find(({ name }) => name === category.name)?.amount || 0), 0));
  }
  const productColor = rows[0].segments.find(({ name }) => name === "住宿费").color;
  assert.equal(rows[1].segments[0].color, productColor);
});

test("members with identical names stay separate and tiny positive expenses retain a segment", () => {
  const { rows } = buildExpenseRanking([
    { ...claims[0], applicantId: "one", amount: 1, items: [{ category: "交通费", amount: 1 }] },
    { ...claims[0], applicantId: "two", amount: 1000.01,
      items: [{ category: "交通费", amount: 0.01 }, { category: "住宿费", amount: 1000 }] },
  ], "department");
  assert.equal(rows.length, 2);
  assert.notEqual(rows[0].key, rows[1].key);
  assert.equal(rows[0].segments.length, 2);
  assert.ok(rows[0].segments.find(({ name }) => name === "交通费").percent > 0);
});

test("legacy claims without details use other and empty or zero amounts do not produce invalid widths", () => {
  const { rows } = buildExpenseRanking([
    { applicantId: "old", applicant: "旧单据", amount: 100 },
    { applicantId: "zero", applicant: "零金额", amount: 0, items: [{ category: "交通费", amount: 0 }] },
  ], "department");
  assert.deepEqual(rows[0].segments.map(({ name, amount, percent }) => ({ name, amount, percent })), [
    { name: "其他", amount: 100, percent: 100 },
  ]);
  assert.equal(rows[1].percent, 0);
  assert.deepEqual(rows[1].segments, []);
  assert.deepEqual(buildExpenseRanking([], "company"), { rows: [], categories: [] });
  assert.deepEqual(buildExpenseRanking(claims, "personal"), { rows: [], categories: buildExpenseRanking(claims, "company").categories });
});

test("currency accumulation stays exact and category colors persist across report scopes", () => {
  const input = [{ ...claims[0], amount: 0.3, items: [
    { category: "自定义费用", amount: 0.1 }, { category: "自定义费用", amount: 0.2 },
  ] }];
  const member = buildExpenseRanking(input, "department").rows[0];
  const department = buildExpenseRanking(input, "company").rows[0];
  assert.equal(member.segments[0].amount, 0.3);
  assert.equal(member.segments[0].percent, 100);
  assert.equal(member.segments[0].color, department.segments[0].color);
});
