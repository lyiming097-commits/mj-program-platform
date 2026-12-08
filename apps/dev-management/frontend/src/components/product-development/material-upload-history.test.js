import assert from "node:assert/strict";
import test from "node:test";
import { createAttachmentUploadQueue } from "./attachment-upload-queue.js";
import { materialUploaderName, materialUploadPreferenceKey, temporaryMaterialUploads } from "./material-upload-history.js";

test("成功记录与临时任务去重，失败、跳过和取消仍属于本次队列", () => {
  const tasks = [
    { id: 'success', status: 'succeeded', result: { uploadRecordId: 1 } },
    { id: 'skipped', status: 'succeeded', result: { skipped: true } },
    { id: 'failed', status: 'failed' }, { id: 'cancel', status: 'cancelled' },
  ];
  assert.deepEqual(temporaryMaterialUploads(tasks, [{ id: 1 }]).map(row => row.id), ['skipped', 'failed', 'cancel']);
  assert.equal(temporaryMaterialUploads(tasks, []).length, 4);
  assert.equal(materialUploaderName({}), '未知上传人');
  assert.equal(materialUploaderName({ uploadedByName: '演示人员' }), '演示人员');
  assert.equal(temporaryMaterialUploads([{ status: 'cancelled', uploadOptions: { operationId: 'saved-before-cancel' } }], [{ id: 2, operationId: 'saved-before-cancel' }]).length, 0);
});

test("显示偏好隔离产品来源、用户、代理身份和资料区", () => {
  const scope = { productSource: 'archive', productArchiveId: 10, materialArea: 'production' };
  const key = materialUploadPreferenceKey('user:actor', scope);
  assert.equal(materialUploadPreferenceKey(JSON.stringify(['user', 'actor', 'login-a', true]), scope),
    materialUploadPreferenceKey(JSON.stringify(['user', 'actor', 'login-b', true]), scope));
  for (const [identity, target] of [
    ['other:actor', scope], ['user:other', scope], ['user:actor', { ...scope, materialArea: 'development' }],
    ['user:actor', { ...scope, productSource: 'custom', customProductId: 10, productArchiveId: null }],
  ]) assert.notEqual(materialUploadPreferenceKey(identity, target), key);
});

test("资料任务保留结果，清理不移除进行中任务，其他上传仍自动清理", async () => {
  const removed = [], uploads = [];
  const queue = createAttachmentUploadQueue({
    upload: async (...args) => { uploads.push(args); return { uploadRecordId: uploads.length }; },
    scheduleRemoval: callback => removed.push(callback),
  });
  queue.enqueueMany([{ name: 'a.txt', size: 1 }, { name: 'b.txt', size: 2 }], file => ({
    entityType: 'version', entityId: '1', materialScope: { productArchiveId: 1 }, uploadOptions: { operationId: file.name },
  }));
  await queue.whenIdle();
  assert.equal(removed.length, 0);
  assert.equal(queue.tasks.value[0].result.uploadRecordId, 1);
  assert.notEqual(uploads[0][4].operationId, uploads[1][4].operationId);
  assert.ok(queue.dismiss(queue.tasks.value[0].id));
  queue.enqueue({ entityType: 'task', entityId: '2', file: { name: 'c.txt', size: 1 } });
  await queue.whenIdle();
  assert.equal(removed.length, 1);
});
