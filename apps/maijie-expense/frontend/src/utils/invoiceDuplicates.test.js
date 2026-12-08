import assert from "node:assert/strict";
import test from "node:test";
import { File } from "node:buffer";
import { webcrypto } from "node:crypto";
import { duplicateInvoicePair, findInvoiceDuplicate, findReceiptDuplicate, invoiceDuplicateKey, receiptFingerprint, receiptFingerprintIndex, rememberReceiptFingerprint } from "./invoiceDuplicates.js";

if (!globalThis.crypto) Object.defineProperty(globalThis, "crypto", { value: webcrypto });

test("invoice matching preserves leading zeros and agrees across whitespace/case", () => {
  const original = { invoiceNo: " 00a 123\n" };
  const candidate = { invoiceNo: "00A123" };
  assert.equal(invoiceDuplicateKey(original), "00A123");
  assert.equal(findInvoiceDuplicate([original], candidate), 0);
  assert.equal(findInvoiceDuplicate([candidate], candidate), -1, "an existing line never matches itself");
  assert.deepEqual(duplicateInvoicePair([original, { invoiceNo: "other" }, candidate]), [0, 2]);
});

test("blank numbers, different numbers, and invoice-free expenses are not duplicates", () => {
  const original = { invoiceNo: "000123", amount: 100, invoiceDate: "2026-10-13" };
  assert.equal(findInvoiceDuplicate([original], { invoiceNo: "123", amount: 100, invoiceDate: "2026-10-13" }), -1);
  assert.equal(findInvoiceDuplicate([original], { invoiceNo: "000123", requiresInvoice: false }), -1);
  assert.equal(duplicateInvoicePair([{ invoiceNo: "" }, { invoiceNo: " " }]), null);
  assert.equal(duplicateInvoicePair([original, { invoiceNo: "000123", requiresInvoice: false }]), null);
});

test("renamed exact copies match, while equal filenames/sizes with different contents remain", async () => {
  const first = new File(["invoice A"], "original.pdf");
  const copy = new File(["invoice A"], "renamed.pdf", { lastModified: 123 });
  const distinct = new File(["invoice B"], "original.pdf");
  assert.equal(first.size, distinct.size);
  const item = { receiptFiles: [{ file: first }] };
  const index = await receiptFingerprintIndex([item]);
  assert.equal(findReceiptDuplicate(index, await receiptFingerprint(copy), [item]), 0);
  assert.equal(findReceiptDuplicate(index, await receiptFingerprint(distinct), [item]), -1);
});

test("batch registration excludes removed lines and does not carry into a new claim", async () => {
  const file = new File(["same invoice"], "invoice.pdf");
  const fingerprint = await receiptFingerprint(file);
  const first = {}, second = {};
  const index = new Map();
  rememberReceiptFingerprint(index, fingerprint, first);
  assert.equal(findReceiptDuplicate(index, fingerprint, [first]), 0);
  assert.equal(findReceiptDuplicate(index, fingerprint, [second]), -1);
  rememberReceiptFingerprint(index, fingerprint, second);
  assert.equal(findReceiptDuplicate(index, fingerprint, [second]), 0);
  assert.equal(findReceiptDuplicate(index, fingerprint, []), -1);
});

test("missing originals and route/supplement files cannot suppress a new receipt", async () => {
  const file = new File(["original receipt"], "invoice.pdf");
  const item = { receiptFiles: [{ file, available: false }], routeFiles: [{ file }], supplementFiles: [{ file }] };
  const index = await receiptFingerprintIndex([item]);
  assert.equal(findReceiptDuplicate(index, await receiptFingerprint(file), [item]), -1);
  assert.equal(findReceiptDuplicate(index, "", [item]), -1);
});

test("saved rows still match by invoice number, and unreadable hashing leaves OCR available", async () => {
  const existing = { invoiceNo: "SAVED-001", receiptFiles: [{ id: 1, name: "invoice.pdf" }] };
  const index = await receiptFingerprintIndex([existing]);
  assert.equal(index.size, 0);
  assert.equal(findInvoiceDuplicate([existing], { invoiceNo: "saved-001" }), 0);
  assert.equal(await receiptFingerprint({ arrayBuffer: async () => { throw new Error("read failed"); } }), "");
});
