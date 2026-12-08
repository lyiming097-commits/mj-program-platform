import assert from "node:assert/strict";
import test from "node:test";

import { attachmentKey, formatAttachmentSize, isImageAttachment } from "./attachmentFiles.js";

test("image attachments are detected from trusted mime type or filename", () => {
  assert.equal(isImageAttachment({ name: "receipt.PNG", type: "image/png" }), true);
  assert.equal(isImageAttachment({ name: "photo.jpeg", type: "" }), true);
  assert.equal(isImageAttachment({ name: "invoice.pdf", type: "application/pdf" }), false);
});

test("attachment labels use stable keys and readable sizes", () => {
  assert.equal(attachmentKey({ id: 42 }, 0), "server-42");
  assert.equal(attachmentKey({ name: "invoice.pdf", size: 1536 }, 2), "local-invoice.pdf-1536-2");
  assert.equal(formatAttachmentSize(1536), "1.5 KB");
  assert.equal(formatAttachmentSize(2 * 1024 * 1024), "2 MB");
});
