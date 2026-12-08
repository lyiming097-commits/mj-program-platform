import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  acceptedAttachmentFiles,
  ATTACHMENT_UPLOAD_TIMEOUT_MS,
  attachmentUploadError,
  clipboardAttachmentFiles,
  isTextEditingTarget,
  MAX_ATTACHMENT_UPLOAD_BYTES,
} from "./attachment-upload.js";

const directory = path.dirname(fileURLToPath(import.meta.url));

test("attachment upload accepts 500 MiB and rejects one byte more", () => {
  assert.equal(MAX_ATTACHMENT_UPLOAD_BYTES, 524288000);
  assert.equal(attachmentUploadError({ name: "allowed.bin", size: MAX_ATTACHMENT_UPLOAD_BYTES }), "");
  assert.equal(
    attachmentUploadError({ name: "too-large.bin", size: MAX_ATTACHMENT_UPLOAD_BYTES + 1 }),
    "too-large.bin 超过 500MB",
  );
  const errors = [];
  assert.deepEqual(
    acceptedAttachmentFiles(
      [
        { name: "allowed.bin", size: MAX_ATTACHMENT_UPLOAD_BYTES },
        { name: "too-large.bin", size: MAX_ATTACHMENT_UPLOAD_BYTES + 1 },
      ],
      (message) => errors.push(message),
    ).map((file) => file.name),
    ["allowed.bin"],
  );
  assert.deepEqual(errors, ["too-large.bin 超过 500MB"]);
});

test("clipboard attachment extraction prefers direct files without duplicating item files", () => {
  const files = [
    { name: "screen.png", size: 120 },
    { name: "spec.pdf", size: 240 },
  ];
  let fallbackReads = 0;
  assert.deepEqual(clipboardAttachmentFiles({
    files,
    items: [{ kind: "file", getAsFile: () => {
      fallbackReads += 1;
      return files[0];
    } }],
  }), files);
  assert.equal(fallbackReads, 0);
});

test("clipboard attachment extraction falls back to file items and ignores text", () => {
  const screenshot = { name: "clipboard.png", size: 320 };
  const document = { name: "copied.docx", size: 640 };
  assert.deepEqual(clipboardAttachmentFiles({
    files: [],
    items: [
      { kind: "string", getAsFile: () => ({ name: "text.txt" }) },
      { kind: "file", getAsFile: () => screenshot },
      { kind: "file", getAsFile: () => null },
      { kind: "file", getAsFile: () => document },
    ],
  }), [screenshot, document]);
  assert.deepEqual(clipboardAttachmentFiles(null), []);
});

test("attachment paste leaves text controls and contenteditable surfaces to the browser", () => {
  const input = (type) => ({ type });
  const target = ({ inputElement = null, editable = false, textarea = false } = {}) => ({
    nodeType: 1,
    isContentEditable: editable,
    closest: (selector) => selector === "input" ? inputElement : textarea && selector.includes("textarea") ? {} : null,
  });
  assert.equal(isTextEditingTarget(target({ inputElement: input("text") })), true);
  assert.equal(isTextEditingTarget(target({ inputElement: input("search") })), true);
  assert.equal(isTextEditingTarget(target({ textarea: true })), true);
  assert.equal(isTextEditingTarget(target({ editable: true })), true);
  assert.equal(isTextEditingTarget(target({ inputElement: input("date") })), false);
  assert.equal(isTextEditingTarget(target()), false);
  assert.equal(isTextEditingTarget(null), false);
});

test("output upload controls share the desktop title header at every width", async () => {
  const source = await readFile(path.join(directory, "ProjectsBoard.vue"), "utf8");

  assert.match(source, /class="pd-output-section" aria-label="成果附件"/);
  const header = source.match(/<div class="pd-output-header">[\s\S]*?<section class="pd-output-section"/)?.[0] || "";
  assert.match(header, /class="pd-output-title-row"/);
  assert.match(header, /v-if="output\.id && !projectLocked" class="pd-output-upload-actions" role="group"/);
  assert.match(header, />上传链接<\/button>[\s\S]*<ProductAttachmentPicker[\s\S]*class="pd-output-paste-field"/);

  assert.match(source, /class="pd-output-paste-field"[\s\S]*readonly[\s\S]*placeholder="粘贴附件（Ctrl\+V \/ Cmd\+V）"[\s\S]*aria-keyshortcuts="Control\+V Meta\+V"[\s\S]*:disabled="outputAttachmentBusy\(output\)"[\s\S]*@paste="pasteOutputAttachments\(output, \$event\)"/);
  assert.match(source, /<ProductAttachmentPicker[\s\S]*:disabled="outputAttachmentBusy\(output\)"[\s\S]*@change="uploadOutputAttachment\(output, \$event\)"/);

  const desktopStyles = source;
  assert.match(desktopStyles, /\.pd-output-header \{[^}]*flex-wrap: wrap;/);
  assert.match(desktopStyles, /\.pd-output-header > \.pd-output-title-row \{[^}]*flex: 0 1 auto;[^}]*max-width: 100%;/);
  assert.match(desktopStyles, /\.pd-output-upload-actions \{[^}]*justify-content: flex-start;/);
  assert.doesNotMatch(desktopStyles, /margin-left: auto/);
  assert.match(desktopStyles, /\.pd-output-upload-actions :deep\(button\) \{[^}]*width: 96px;[^}]*height: 32px;/);
  assert.match(desktopStyles, /\.pd-output-paste-field \{ display: block;/);
  assert.match(desktopStyles, /\.pd-output-actions \{ justify-content: flex-start;/);
  assert.equal((source.match(/@paste="pasteOutputAttachments\(output, \$event\)"/g) || []).length, 1);
});

test("pasted and selected output attachments share validation and queueing", async () => {
  const source = await readFile(path.join(directory, "ProjectsBoard.vue"), "utf8");
  const enqueueFunction = source.match(/function enqueueOutputAttachments[\s\S]*?\n}\n\nfunction uploadOutputAttachment/)?.[0] || "";
  const pasteFunction = source.match(/function pasteOutputAttachments[\s\S]*?\n}\n\nfunction normalizeParticipantEmployee/)?.[0] || "";

  assert.match(enqueueFunction, /acceptedAttachmentFiles\(files, notify\)/);
  assert.match(enqueueFunction, /attachmentUploadQueue\.enqueueMany\(validFiles/);
  assert.match(enqueueFunction, /entityType: "stageOutput"/);
  assert.match(enqueueFunction, /category: "stage-output"/);
  assert.match(source, /function uploadOutputAttachment[\s\S]*enqueueOutputAttachments\(output, files\)/);
  assert.match(pasteFunction, /event\.preventDefault\(\)/);
  assert.match(pasteFunction, /clipboardAttachmentFiles\(event\.clipboardData\)/);
  assert.match(pasteFunction, /剪贴板中没有可上传的附件/);
  assert.match(pasteFunction, /enqueueOutputAttachments\(output, files\)/);
  assert.doesNotMatch(source, /@paste="pasteOutputContent/);
});

test("all attachment entry points share the upload contract", async () => {
  const [apiSource, requirementsSource, tasksSource, projectsSource, versionsSource] = await Promise.all([
    readFile(path.join(directory, "..", "..", "api", "dev-management.js"), "utf8"),
    readFile(path.join(directory, "RequirementsBoard.vue"), "utf8"),
    readFile(path.join(directory, "TasksBoard.vue"), "utf8"),
    readFile(path.join(directory, "ProjectsBoard.vue"), "utf8"),
    readFile(path.join(directory, "VersionsBoard.vue"), "utf8"),
  ]);

  assert.equal(ATTACHMENT_UPLOAD_TIMEOUT_MS, 30 * 60 * 1000);
  assert.match(apiSource, /apiUploadWithProgress\([\s\S]*timeoutMs:\s*ATTACHMENT_UPLOAD_TIMEOUT_MS/);
  assert.doesNotMatch(apiSource, /fetchAttachmentDownload/);
  assert.match(requirementsSource, /acceptedAttachmentFiles\(files, notify\)/);
  assert.match(tasksSource, /acceptedAttachmentFiles\(files, notify\)/);
  assert.match(tasksSource, /attachmentUploadQueue\.enqueueMany\(validFiles/);
  assert.equal((projectsSource.match(/acceptedAttachmentFiles\(files, notify\)/g) || []).length, 2);
  assert.match(versionsSource, /acceptedAttachmentFiles\(files, notify\)/);
  assert.doesNotMatch(
    [requirementsSource, tasksSource, projectsSource, versionsSource].join("\n"),
    /20\s*\*\s*1024\s*\*\s*1024|超过 20MB/,
  );
});

test("requirement attachment maintenance is confined to edit mode", async () => {
  const [source, softwareSource, pickerSource] = await Promise.all([
    readFile(path.join(directory, "RequirementsBoard.vue"), "utf8"),
    readFile(path.join(directory, "SoftwareDefectsBoard.vue"), "utf8"),
    readFile(path.join(directory, "ProductAttachmentPicker.vue"), "utf8"),
  ]);
  const editStart = source.indexOf('<div v-if="drawerEditing" class="product-drawer-body product-form-body">');
  const detailStart = source.indexOf('<div v-else class="product-drawer-body product-detail-body">', editStart);
  const footerStart = source.indexOf('<footer class="product-drawer-foot">', detailStart);

  assert.ok(editStart >= 0 && detailStart > editStart && footerStart > detailStart);
  const editTemplate = source.slice(editStart, detailStart);
  const detailTemplate = source.slice(detailStart, footerStart);

  assert.match(editTemplate, /<h3>附件<\/h3>[\s\S]*ProductAttachmentLink/);
  assert.match(editTemplate, /解除附件关联/);
  assert.match(editTemplate, /<ProductAttachmentPicker[\s\S]*id="requirement-edit-attachments"/);
  assert.match(editTemplate, /<ProductAttachmentPicker[\s\S]*paste-hint/);
  assert.match(editTemplate, /:disabled="saving \|\| selectedRequirementAttachmentBusy"/);
  assert.match(source, /@paste="handleRequirementAttachmentPaste"/);
  assert.match(source, /function handleRequirementAttachmentPaste[\s\S]*drawerEditing\.value[\s\S]*canMaintainRequirementAttachments/);
  assert.match(source, /function handleRequirementAttachmentPaste[\s\S]*clipboardAttachmentFiles\(event\.clipboardData\)[\s\S]*event\.preventDefault\(\)/);
  assert.match(softwareSource, /@paste="handleRequirementAttachmentPaste"/);
  assert.match(softwareSource, /function handleRequirementAttachmentPaste[\s\S]*drawerEditing\.value[\s\S]*canMaintainRequirementAttachments/);
  assert.match(softwareSource, /<ProductAttachmentPicker[\s\S]*paste-hint/);
  assert.match(pickerSource, /pasteHint: \{ type: Boolean, default: false \}/);
  assert.match(pickerSource, /Ctrl\+V \/ Cmd\+V/);
  assert.match(detailTemplate, /<h3 id="requirement-detail-attachments-heading">附件<\/h3>[\s\S]*ProductAttachmentLink/);
  assert.doesNotMatch(detailTemplate, /ProductAttachmentPicker|unlinkRequirementAttachment|解除附件关联/);

  const cancelEdit = source.match(/function cancelDetailEdit\(\) \{[\s\S]*?\n\}/)?.[0] || "";
  assert.doesNotMatch(cancelEdit, /attachments|unlinkRequirementAttachment/);
  assert.match(source, /function enqueueRequirementAttachmentFiles[\s\S]*acceptedAttachmentFiles\(files, notify\)[\s\S]*attachmentUploadQueue\.enqueueMany/);
  assert.match(source, /function uploadRequirementAttachment[\s\S]*enqueueRequirementAttachmentFiles\(files\)/);
});

test("version attachments are delegated to the shared background queue", async () => {
  const source = await readFile(path.join(directory, "VersionsBoard.vue"), "utf8");
  const uploadFunction = source.match(/function uploadVersionFiles[\s\S]*?\n}\n\nfunction selectVersionAttachments/)?.[0] || "";
  assert.match(uploadFunction, /attachmentUploadQueue\.enqueueMany/);
  assert.match(source, /attachmentUploadQueue\.subscribe[\s\S]*mergeVersionAttachment/);
  assert.doesNotMatch(uploadFunction, /await uploadAttachment|saving\.value/);
});
