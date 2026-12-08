import assert from "node:assert/strict";
import { test } from "node:test";
import { inspectInvoiceBatch } from "./invoiceUploadBatch.js";

const air = { name: "航空凭证.pdf", invoiceType: "航空运输电子客票" };
const rail = { name: "铁路凭证.png", invoiceType: "铁路电子客票" };
const unknown = { name: "模糊凭证.jpg", invoiceType: "其他票据" };
const recognize = async entry => ({ status: "partial", fields: { invoiceType: entry.invoiceType } });

test("mixed air and rail uploads produce no accepted receipts", async () => {
  const batch = await inspectInvoiceBatch([air, rail], recognize);
  assert.deepEqual(batch.receipts, []);
  assert.match(batch.error, /航空运输电子客票.*铁路电子客票.*分开上传/);
});

test("matching types can use different formats and keep their OCR results", async () => {
  const second = { ...air, name: "第二张航空凭证.ofd" };
  const progress = [];
  const batch = await inspectInvoiceBatch([air, second], recognize, { onProgress: count => progress.push(count) });
  assert.equal(batch.error, "");
  assert.deepEqual(batch.receipts.map(receipt => receipt.entry), [air, second]);
  assert.deepEqual(progress, [1, 2]);
});

test("unknown and failed classifications can be handled separately without bypassing batch checks", async () => {
  assert.match((await inspectInvoiceBatch([air, unknown], recognize)).error, /模糊凭证\.jpg.*单独上传/);
  assert.equal((await inspectInvoiceBatch([unknown], recognize)).error, "");
  const failing = async () => { throw new Error("OCR 暂不可用"); };
  assert.equal((await inspectInvoiceBatch([unknown], failing)).receipts[0].error, "OCR 暂不可用");
  assert.match((await inspectInvoiceBatch([air, unknown], failing)).error, /单独上传/);
});
