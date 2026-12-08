import assert from "node:assert/strict";
import test from "node:test";
import { createExpenseClaimFormData } from "./expenseClaimPayload.js";
import { expenseRecognitionState } from "./invoiceRecognition.js";
import { approvalFieldPayload } from "./approvalItemFields.js";

test("independent approval saves omit unrelated amounts, bearers and attachment mutations", () => {
  const item = { accountingSubject: "差旅费-跨区交通费", matterGroupId: "g1", description: "修订说明", date: "2026-11-25",
    origin: "杭州", destination: "上海", amount: 0, accountingDepartment: null,
    receiptFiles: [{ id: 17 }], supplementFiles: [{ file: new File(["proof"], "proof.png") }] };
  for (const [field, key] of [["accountingSubject", "accountingSubject"], ["matterGroup", "matterGroupId"],
    ["description", "description"], ["date", "date"], ["origin", "origin"], ["destination", "destination"]]) {
    const form = createExpenseClaimFormData({ editField: field, items: [approvalFieldPayload(item, field)] });
    assert.deepEqual(JSON.parse(form.get("payload")).items, [{ [key]: item[key] }]);
    assert.deepEqual([...form.keys()], ["payload", "attachments"]);
    assert.equal(form.get("attachments"), "[]");
  }
  assert.equal(item.receiptFiles[0].id, 17);
  assert.equal(item.supplementFiles[0].file.name, "proof.png");
});

test("ownership-only approval transport keeps the strict field contract without empty attachment fields", () => {
  const payload = { editField: "accountingDepartment", revision: 4,
    items: [{ expenseAttribution: "project" }] };
  const form = createExpenseClaimFormData(payload);
  assert.deepEqual(JSON.parse(form.get("payload")), payload);
  assert.deepEqual([...form.keys()], ["payload", "attachments"]);
  assert.equal(form.get("attachments"), "[]");
});

test("draft upload retains OCR results and missing-field explanations alongside attachments", () => {
  const file = new File(["image"], "invoice.jpg", { type: "image/jpeg" });
  for (const status of ["recognized", "partial", "failed"]) {
    const recognition = {
      recognitionStatus: status, recognitionConfidence: 67,
      recognitionMissingFields: status === "recognized" ? [] : ["购买方名称"],
      recognitionMessage: status === "recognized" ? "" : "请核对并补充购买方名称",
      buyerNameFromCompany: status !== "recognized",
    };
    const original = { id: "draft-test", items: [{ ...recognition, invoiceNo: "12345678", date: "2026-10-09", amount: 100, invoiceType: "增值税电子普通发票", receiptFiles: [{ name: file.name, file }, { id: 7, name: "existing.pdf" }] }] };
    const data = createExpenseClaimFormData(original);
    const item = JSON.parse(data.get("payload")).items[0];
    for (const [key, value] of Object.entries(recognition)) assert.deepEqual(item[key], value, key);
    assert.equal(expenseRecognitionState(item).value, status);
    assert.deepEqual(item.receiptFiles, [{ id: 7, name: "existing.pdf" }]);
    assert.deepEqual(JSON.parse(data.get("attachments")), [{ field: "attachment_0", itemIndex: 0, kind: "receipt" }]);
    assert.equal(data.get("attachment_0").name, "invoice.jpg");
    assert.equal(item.hasReceipt, true);
    assert.equal(original.items[0].receiptFiles.length, 2, "transport must not modify the editable form");
  }
});

test("money, bearers and project requests never include other draft fields", () => {
  const item = { amount: 0, invoiceAmount: 106, amountWithoutTax: 100, approvalAmounts: { amountWithoutTax: 99, deductibleTax: 5 },
    description: "", date: "", projectId: "p1", accountingDepartment: { bearers: [{ id: "u", amount: 10 }] },
    receiptFiles: [{ id: 17 }], supplementFiles: [{ file: new File(["proof"], "proof.png") }] };
  for (const [field, expected] of [["amount", { amount: 0 }], ["originalInvoiceAmount", { invoiceAmount: 106 }],
    ["amountWithoutTax", { amountWithoutTax: 99 }], ["deductibleTax", { deductibleTax: 5 }],
    ["net", { amountWithoutTax: 99 }], ["tax", { deductibleTax: 5 }],
    ["accountingBearers", { accountingDepartment: item.accountingDepartment }], ["project", { projectId: "p1" }]]) {
    const data = createExpenseClaimFormData({ editField: field, items: [approvalFieldPayload(item, field)] });
    assert.deepEqual(JSON.parse(data.get("payload")).items, [expected]);
    assert.equal(data.get("attachments"), "[]");
  }
});

test("supplement upload and explicit deletion omit unedited receipt lists and accounting data", () => {
  const original = { receiptFiles: [{ id: 17 }], supplementFiles: [{ id: 18 }], amount: 0, accountingSubject: "", accountingDepartment: null };
  const item = { ...original, supplementFiles: [{ file: new File(["proof"], "proof.png") }] };
  const data = createExpenseClaimFormData({ editField: "files", items: [approvalFieldPayload(item, "files", original)] });
  assert.deepEqual(JSON.parse(data.get("payload")).items, [{ supplementFiles: [] }]);
  assert.deepEqual(JSON.parse(data.get("attachments")), [{ field: "attachment_0", itemIndex: 0, kind: "supplement" }]);
  assert.equal(data.get("attachment_0").name, "proof.png");
  assert.deepEqual(approvalFieldPayload({ ...original, supplementFiles: [] }, "files", original), { supplementFiles: [] });
  assert.equal(original.receiptFiles[0].id, 17);
});

test("receipt recognition sends only changed receipt facts and keeps unrelated rows out of the request", () => {
  const original = { invoiceNo: "OLD", invoiceAmount: 100, receiptFiles: [{ id: 17 }], description: "已填说明", amount: 80, category: "交通费" };
  const item = { ...original, invoiceNo: "NEW", invoiceAmount: 106, description: "OCR 自动说明", category: "火车票" };
  assert.deepEqual(approvalFieldPayload(item, "files", original), {
    receiptFiles: original.receiptFiles, receiptData: { invoiceAmount: 106, invoiceNo: "NEW" },
  });
});
