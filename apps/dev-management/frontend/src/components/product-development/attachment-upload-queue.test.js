import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  appendAttachment,
  createAttachmentUploadQueue,
} from "./attachment-upload-queue.js";

const directory = path.dirname(fileURLToPath(import.meta.url));
const flush = () => new Promise((resolve) => setImmediate(resolve));

function controlledUploader() {
  const calls = [];
  const upload = (entityType, entityId, file, category, options) => new Promise((resolve, reject) => {
    const call = { entityType, entityId, file, category, options, resolve, reject };
    options.signal.addEventListener("abort", () => {
      const error = new Error("上传已取消");
      error.name = "AbortError";
      reject(error);
    }, { once: true });
    calls.push(call);
  });
  return { calls, upload };
}

test("queue uploads serially, reports processing, and continues after failure", async () => {
  const uploader = controlledUploader();
  const removals = [];
  const completed = [];
  const broadcasts = [];
  const queue = createAttachmentUploadQueue({
    upload: uploader.upload,
    scheduleRemoval: (callback) => removals.push(callback),
  });
  queue.subscribe((event) => broadcasts.push(`${event.entityType}:${event.entityId}:${event.attachment.id}`));
  queue.enqueueMany([
    { name: "first.pdf", size: 100 },
    { name: "second.pdf", size: 200 },
    { name: "third.pdf", size: 300 },
  ], {
    entityType: "task",
    entityId: 7,
    onSuccess: (attachment) => completed.push(attachment.id),
  });
  await flush();
  assert.equal(uploader.calls.length, 1);
  uploader.calls[0].options.onProgress({ loaded: 100, total: 100, phase: "processing" });
  assert.equal(queue.tasks.value[0].status, "processing");
  uploader.calls[0].resolve({ id: 1 });
  await flush();
  assert.equal(uploader.calls.length, 2);
  const uploadError = new Error("连接中断");
  uploadError.code = "UPLOAD_FAILED";
  uploadError.requestId = "request-2";
  uploader.calls[1].reject(uploadError);
  await flush();
  assert.equal(uploader.calls.length, 3);
  uploader.calls[2].resolve({ id: 3 });
  await queue.whenIdle();

  assert.deepEqual(completed, [1, 3]);
  assert.deepEqual(broadcasts, ["task:7:1", "task:7:3"]);
  const failedTask = queue.tasks.value.find((task) => task.fileName === "second.pdf");
  assert.equal(failedTask.status, "failed");
  assert.equal(failedTask.errorCode, "UPLOAD_FAILED");
  assert.equal(failedTask.requestId, "request-2");
  assert.equal(queue.hasPendingUploads.value, false);
  assert.equal(removals.length, 2);
});

test("queue cancellation, retry, target locks, and attachment merging are stable", async () => {
  const uploader = controlledUploader();
  const queue = createAttachmentUploadQueue({ upload: uploader.upload, scheduleRemoval: () => {} });
  const firstId = queue.enqueue({
    entityType: "version",
    entityId: 88,
    file: { name: "firmware.bin", size: 500 },
  });
  const secondId = queue.enqueue({
    entityType: "version",
    entityId: 89,
    file: { name: "notes.txt", size: 20 },
  });
  await flush();
  assert.equal(queue.hasPendingForTarget("version", 88), true);
  assert.deepEqual(queue.pendingTargetIds("version"), ["88", "89"]);
  assert.equal(queue.cancel(secondId), true);
  assert.equal(queue.cancel(firstId), true);
  await queue.whenIdle();
  assert.equal(queue.tasks.value.length, 0);

  const failedId = queue.enqueue({
    entityType: "requirement",
    entityId: 3,
    file: { name: "design.pdf", size: 40 },
  });
  await flush();
  uploader.calls.at(-1).reject(new Error("暂时失败"));
  await queue.whenIdle();
  assert.equal(queue.tasks.value[0].status, "failed");
  assert.equal(queue.retry(failedId), true);
  await flush();
  uploader.calls.at(-1).resolve({ id: 10 });
  await queue.whenIdle();
  assert.equal(queue.tasks.value[0].status, "succeeded");

  assert.deepEqual(appendAttachment([{ id: 10, name: "old" }], { id: 10, name: "new" }), [
    { id: 10, name: "new" },
  ]);
});

test("app and all attachment entry points use the global non-blocking queue", async () => {
  const frontendRoot = path.join(directory, "..", "..");
  const [app, panel, requirements, tasks, projects, versions] = await Promise.all([
    readFile(path.join(frontendRoot, "App.vue"), "utf8"),
    readFile(path.join(frontendRoot, "components", "AttachmentUploadPanel.vue"), "utf8"),
    readFile(path.join(directory, "RequirementsBoard.vue"), "utf8"),
    readFile(path.join(directory, "TasksBoard.vue"), "utf8"),
    readFile(path.join(directory, "ProjectsBoard.vue"), "utf8"),
    readFile(path.join(directory, "VersionsBoard.vue"), "utf8"),
  ]);
  const boards = [requirements, tasks, projects, versions].join("\n");

  assert.match(app, /<AttachmentUploadPanel\s*\/>/);
  assert.match(app, /attachmentUploadQueue\.hasPendingUploads\.value/);
  assert.match(app, /function handleBeforeUnload[\s\S]*attachmentUploadQueue\.hasPendingUploads\.value/);
  assert.match(panel, /<progress/);
  assert.match(panel, /aria-live="polite"/);
  assert.match(panel, /服务器处理中/);
  assert.match(panel, /uploadQueue\.cancel/);
  assert.match(panel, /uploadQueue\.retry/);
  assert.equal((boards.match(/useAttachmentUploadQueue\(\)/g) || []).length, 4);
  assert.doesNotMatch(boards, /await uploadAttachment\(/);
});

test("upload panel stays above previews, confirmations above uploads, and feedback above confirmations", async () => {
  const frontendRoot = path.join(directory, "..", "..");
  const [app, panel, preview, toast, styles] = await Promise.all([
    readFile(path.join(frontendRoot, "App.vue"), "utf8"),
    readFile(path.join(frontendRoot, "components", "AttachmentUploadPanel.vue"), "utf8"),
    readFile(path.join(directory, "ProductAttachmentPreview.vue"), "utf8"),
    readFile(path.join(frontendRoot, "components", "DevManagementToast.vue"), "utf8"),
    readFile(path.join(frontendRoot, "styles.css"), "utf8"),
  ]);

  assert.match(panel, /<Teleport to="body">[\s\S]*data-testid="attachment-upload-panel"/);
  assert.match(panel, /\.attachment-upload-panel\s*\{[\s\S]*?z-index:\s*2250;/);
  assert.match(preview, /\.attachment-preview-layer\s*\{[^}]*z-index:\s*2200;/);
  assert.match(toast, /\.dev-management-toast\s*\{[\s\S]*?z-index:\s*var\(--dev-management-layer-feedback,/);
  assert.match(app, /title="附件仍在上传"[\s\S]*?:z-index="2300"/);
  const feedbackLayer = Number(styles.match(/--dev-management-layer-feedback:\s*(\d+);/)?.[1]);
  assert.ok(feedbackLayer > 2700, "feedback must remain above the app's highest confirmation layer");
});
