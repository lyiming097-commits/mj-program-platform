import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";

import {
  attachmentNativeDownloadUrl,
  attachmentPreviewKind,
  downloadAttachmentFile,
  formatAttachmentSize,
  previewLimitMessage,
} from "./attachment-preview.js";

test("attachmentPreviewKind recognizes common preview formats", () => {
  assert.equal(attachmentPreviewKind({ name: "design.PNG" }), "image");
  assert.equal(attachmentPreviewKind({ name: "manual.bin", contentType: "application/pdf" }), "pdf");
  assert.equal(attachmentPreviewKind({ name: "report.docx" }), "docx");
  assert.equal(attachmentPreviewKind({ name: "budget.xlsx" }), "spreadsheet");
  assert.equal(attachmentPreviewKind({ name: "prototype.html" }), "html");
  assert.equal(attachmentPreviewKind({ name: "legacy.htm" }), "html");
  assert.equal(attachmentPreviewKind({ name: "events.log" }), "text");
  assert.equal(attachmentPreviewKind({ name: "slides.pptx" }), "unsupported");
  assert.equal(attachmentPreviewKind({ name: "legacy.xls", contentType: "application/vnd.ms-excel" }), "unsupported");
  assert.equal(attachmentPreviewKind({ name: "archive.zip" }), "unsupported");
});

test("attachmentPreviewKind falls back to the MIME type", () => {
  assert.equal(attachmentPreviewKind({ name: "download", contentType: "video/mp4" }), "video");
  assert.equal(attachmentPreviewKind({ name: "download", contentType: "text/html; charset=utf-8" }), "html");
  assert.equal(attachmentPreviewKind({ name: "download", contentType: "text/plain; charset=utf-8" }), "text");
});

test("preview limits only apply to parsed formats", () => {
  assert.match(previewLimitMessage("docx", 21 * 1024 * 1024), /20MB/);
  assert.match(previewLimitMessage("html", 21 * 1024 * 1024), /20MB/);
  assert.match(previewLimitMessage("text", 6 * 1024 * 1024), /5MB/);
  assert.equal(previewLimitMessage("pdf", 100 * 1024 * 1024), "");
});

test("formatAttachmentSize uses compact readable units", () => {
  assert.equal(formatAttachmentSize(0), "0 B");
  assert.equal(formatAttachmentSize(1536), "1.5 KB");
  assert.equal(formatAttachmentSize(2 * 1024 * 1024), "2.0 MB");
});

test("attachmentNativeDownloadUrl resolves same-origin and independent API bases", () => {
  const attachment = { downloadUrl: "/api/dev-management/attachments/1/download" };
  assert.equal(
    attachmentNativeDownloadUrl(attachment, "https://app.example.test"),
    "https://app.example.test/api/dev-management/attachments/1/download",
  );
  assert.equal(
    attachmentNativeDownloadUrl(attachment, "http://127.0.0.1:8000"),
    "http://127.0.0.1:8000/api/dev-management/attachments/1/download",
  );
  assert.equal(attachmentNativeDownloadUrl({}, "https://app.example.test"), "");
});

test("downloadAttachmentFile delegates remote files to the browser without creating a blob", () => {
  const previousDocument = globalThis.document;
  const previousCreateObjectURL = URL.createObjectURL;
  const previousRevokeObjectURL = URL.revokeObjectURL;
  const calls = [];
  const link = {
    style: {},
    click() { calls.push(["click", this.href, this.download, this.target, this.rel]); },
    remove() { calls.push(["remove"]); },
  };
  globalThis.document = {
    createElement: () => link,
    body: { appendChild: () => calls.push(["append"]) },
  };
  URL.createObjectURL = () => {
    calls.push(["unexpected-create-object-url"]);
    return "blob:unexpected";
  };
  URL.revokeObjectURL = (url) => calls.push(["revoke", url]);

  try {
    downloadAttachmentFile(
      { name: "交互原型.html", downloadUrl: "/attachments/1/download" },
      "https://api.example.test",
    );
  } finally {
    globalThis.document = previousDocument;
    URL.createObjectURL = previousCreateObjectURL;
    URL.revokeObjectURL = previousRevokeObjectURL;
  }

  assert.deepEqual(calls, [
    ["append"],
    ["click", "https://api.example.test/attachments/1/download", "交互原型.html", "_blank", "noopener"],
    ["remove"],
  ]);
});

test("downloadAttachmentFile retains object URLs for local pending files", () => {
  const previousDocument = globalThis.document;
  const previousWindow = globalThis.window;
  const previousCreateObjectURL = URL.createObjectURL;
  const previousRevokeObjectURL = URL.revokeObjectURL;
  const calls = [];
  const file = new Blob(["pending file"]);
  const link = {
    style: {},
    click() { calls.push(["click", this.href, this.download]); },
    remove() { calls.push(["remove"]); },
  };
  globalThis.document = {
    createElement: () => link,
    body: { appendChild: () => calls.push(["append"]) },
  };
  globalThis.window = { setTimeout: (callback) => callback() };
  URL.createObjectURL = (value) => {
    assert.equal(value, file);
    calls.push(["create"]);
    return "blob:download-test";
  };
  URL.revokeObjectURL = (url) => calls.push(["revoke", url]);

  try {
    downloadAttachmentFile({ name: "待上传.txt", file }, "https://api.example.test");
  } finally {
    globalThis.document = previousDocument;
    globalThis.window = previousWindow;
    URL.createObjectURL = previousCreateObjectURL;
    URL.revokeObjectURL = previousRevokeObjectURL;
  }

  assert.deepEqual(calls, [
    ["create"],
    ["append"],
    ["click", "blob:download-test", "待上传.txt"],
    ["remove"],
    ["revoke", "blob:download-test"],
  ]);
});

test("attachment entry points use the shared native downloader and keep expired rows non-interactive", async () => {
  const directory = path.dirname(new URL(import.meta.url).pathname);
  const [linkSource, previewSource, canvasSource, apiSource] = await Promise.all([
    readFile(path.join(directory, "ProductAttachmentLink.vue"), "utf8"),
    readFile(path.join(directory, "ProductAttachmentPreview.vue"), "utf8"),
    readFile(path.join(directory, "VersionTreeCanvas.vue"), "utf8"),
    readFile(path.join(directory, "..", "..", "api", "dev-management.js"), "utf8"),
  ]);

  assert.match(linkSource, /downloadAttachmentFile\(props\.attachment, API_BASE_URL\)/);
  assert.match(previewSource, /downloadAttachmentFile\(props\.attachment, API_BASE_URL\)/);
  assert.doesNotMatch(`${linkSource}\n${previewSource}\n${apiSource}`, /fetchAttachmentDownload|downloading/);
  assert.match(apiSource, /expiredAttachments: \(item\.expiredAttachments \|\| \[\]\)\.map\(mapExpiredVersionAttachment\)/);
  assert.match(canvasSource, /selectedExpiredAttachments/);
  assert.match(canvasSource, /<ProductAttachmentLink[\s\S]*?:attachment="attachment"[\s\S]*?expired/);
  assert.match(linkSource, /<span v-if="expired" class="product-attachment-expired"/);
  assert.match(linkSource, /已过期附件/);
  assert.match(linkSource, /<template v-else>[\s\S]*?<button[\s\S]*?ProductAttachmentPreview/);
});
