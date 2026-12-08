import assert from "node:assert/strict";

import { createCsvDocument, serializeCsv } from "../src/utils/csvExport.js";

const cases = [
  ["order:export", "订单编号", { id: "TEST-ORDER-001", name: "自动化测试订单", customer: "自动化测试客户" }],
  ["shipping:export", "物流单号", { id: "TEST-SHIPMENT-001", trackingNo: "TEST-TRACKING-001", goods: "自动化测试产品" }],
  ["invoice:export", "发票号码", { id: "TEST-INVOICE-001", invoiceNo: "TEST-INVOICE-NO-001", amount: 1200 }],
  ["payment:export", "收款凭证", { id: "TEST-PAYMENT-001", voucherNo: "TEST-VOUCHER-001", amount: 800 }],
  ["expense:export", "费用类别", { id: "TEST-EXPENSE-001", category: "自动化测试费用", amount: 100 }],
  ["workshop:export", "生产任务", { id: "TEST-WORKSHOP-001", product: "自动化测试产品", quantity: 10 }],
  ["task:export", "催办内容", { id: "TEST-TASK-001", content: "自动化测试催办内容", title: "自动化测试催办" }],
];

const headers = new Set();
for (const [type, expectedHeader, row] of cases) {
  const document = createCsvDocument({ type, rows: [row] }, {}, type);
  const csv = serializeCsv(document);
  const header = csv.slice(1).split("\n", 1)[0];
  assert.match(header, new RegExp(expectedHeader), `${type} should use its own business columns`);
  assert.match(csv, new RegExp(Object.values(row).find(value => typeof value === "string" && value.includes("-")) || Object.values(row)[0]));
  headers.add(header);
}

assert.ok(headers.size > 4, "business exports must not all reuse the order columns");

const bonus = serializeCsv(createCsvDocument({
  type: "bonus:export",
  variant: "history",
  rows: [{ id: "TEST-BONUS-001", sales: "自动化测试销售", totalBonus: 5200 }],
}));
assert.match(bonus, /奖金合计/);
assert.match(bonus, /5200/);

const relations = serializeCsv(createCsvDocument({
  type: "customer-relation:export",
  variant: "relations",
  rows: [{ date: "2099-01-01", type: "自动化测试沟通", subject: "自动化测试回访", content: "自动化测试确认收货" }],
}));
assert.match(relations, /往来类型/);
assert.match(relations, /自动化测试确认收货/);

console.log(JSON.stringify({ ok: true, exportTypes: cases.length + 2, distinctHeaders: headers.size }));
