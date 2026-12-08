import assert from "node:assert/strict";
import test from "node:test";
import { effectScope, nextTick, ref } from "vue";
import { createTaskSaveQueue } from "./taskSaveQueue.js";
import { useTaskManualArchive } from "./useTaskManualArchive.js";

const clone = value => JSON.parse(JSON.stringify(value));
const tick = () => new Promise(resolve => setImmediate(resolve));
const labelId = "5c547fc5-4299-4e75-80be-806cd7f3f382";
const childId = "5109b530-76ed-42bd-8d27-e1d1a7113281";
const initial = ownerUserId => ({ ownerUserId, version: 0, liveReferences: false, immutableSnapshots: true, archiveWorkflow: 2, workspaceRevision: 1, labels: [], records: [] });
const defer = () => {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
};
const observe = promise => {
  const result = { status: "pending" };
  result.done = promise.then(value => { result.status = "fulfilled"; result.value = value; },
    error => { result.status = "rejected"; result.error = error; });
  return result;
};

function harness(t, shared = {}) {
  const owner = ref("me"), identity = ref("session-1"), readOnly = ref(false), canRead = ref(true);
  const documents = shared.documents || new Map([["me", initial("me")], ["other", initial("other")]]);
  const requests = [], receipts = shared.receipts || new Map();
  const queue = shared.queue || createTaskSaveQueue({ retryDelay: async () => {} });
  function commit(payload) {
    if (receipts.has(payload.requestId)) return clone(receipts.get(payload.requestId));
    const document = documents.get(payload.userId);
    if (payload.version !== document.version) throw Object.assign(new Error("归档已修改，请刷新后重试"), { status: 409 });
    if (payload.action === "create-label") document.labels.push({ id: payload.clientId,
      title: payload.title, parentId: payload.parentId || null, sortOrder: document.labels.length });
    if (payload.action === "rename-label") document.labels.find(label => label.id === payload.labelId).title = payload.title;
    document.version++;
    const result = { ok: true, archive: clone(document) };
    receipts.set(payload.requestId, result);
    return clone(result);
  }
  const api = {
    getPersonalArchive: async userId => ({ archive: clone(documents.get(userId)) }),
    changePersonalArchive: async payload => { requests.push(clone(payload)); return commit(payload); },
  };
  const scope = effectScope();
  const archive = scope.run(() => useTaskManualArchive({ api, queue, owner: () => owner.value,
    identity: () => identity.value, readOnly: () => readOnly.value, canRead: () => canRead.value }));
  t.after(() => { scope.stop(); queue.reset(); });
  return { archive, api, queue, owner, identity, readOnly, canRead, documents, requests, receipts, scope, commit };
}

test("authorized same-owner panes share committed versions before the next queued edit", async t => {
  const left = harness(t), right = harness(t, left);
  await Promise.all([left.archive.load(), right.archive.load()]);
  await left.archive.mutate({ action: "create-label", clientId: labelId, title: "左侧新建" });
  assert.equal(right.archive.data.value.version, 1);
  assert.equal(right.archive.data.value.labels[0].title, "左侧新建");
  await right.archive.mutate({ action: "rename-label", labelId, title: "右侧修改" });
  assert.equal(right.requests[0].version, 1);
  assert.equal(left.archive.data.value.version, 2);
  assert.equal(left.archive.data.value.labels[0].title, "右侧修改");
  assert.equal(left.queue.state().error, "");
});

test("peer archives never cross owner or login identity", async t => {
  const left = harness(t), otherOwner = harness(t, left), otherSession = harness(t, left);
  otherOwner.owner.value = "other";
  otherSession.identity.value = "session-2";
  await Promise.all([left.archive.load(), otherOwner.archive.load(), otherSession.archive.load()]);
  await left.archive.mutate({ action: "create-label", clientId: labelId, title: "隔离内容" });
  assert.equal(otherOwner.archive.data.value.version, 0);
  assert.equal(otherOwner.archive.data.value.labels.length, 0);
  assert.equal(otherSession.archive.data.value.version, 0);
  assert.equal(otherSession.archive.data.value.labels.length, 0);
});

test("peer data cannot initialize unread panes or restore a pane after forbidden access", async t => {
  const left = harness(t), right = harness(t, left), unread = harness(t, left), inactive = harness(t, left);
  await Promise.all([left.archive.load(), right.archive.load(), inactive.archive.load()]);
  inactive.canRead.value = false;
  right.api.getPersonalArchive = async () => { throw Object.assign(new Error("无权限"), { status: 403 }); };
  await right.archive.load({ force: true });
  await left.archive.mutate({ action: "create-label", clientId: labelId, title: "不能泄露" });
  assert.equal(unread.archive.loaded.value, false);
  assert.equal(unread.archive.data.value.labels.length, 0);
  assert.equal(right.archive.loaded.value, false);
  assert.equal(right.archive.data.value.labels.length, 0);
  assert.equal(right.archive.error.value, "无权限");
  assert.equal(inactive.archive.data.value.version, 0);
  assert.equal(inactive.archive.editable.value, false);
});

test("a peer write during the first GET triggers a fresh authorized read after stale GET completes", async t => {
  const left = harness(t), right = harness(t, left), firstRead = defer();
  await left.archive.load();
  const stale = clone(left.documents.get("me"));
  let reads = 0;
  right.api.getPersonalArchive = async userId => ++reads === 1 ? firstRead.promise
    : { archive: clone(right.documents.get(userId)) };
  const loading = right.archive.load();
  await left.archive.mutate({ action: "create-label", clientId: labelId, title: "读取中新增" });
  assert.equal(right.archive.loaded.value, false);
  assert.equal(right.archive.data.value.labels.length, 0);
  firstRead.resolve({ archive: stale });
  await loading;
  await tick();
  assert.equal(reads, 2);
  assert.equal(right.archive.data.value.version, 1);
  assert.equal(right.archive.data.value.labels[0].title, "读取中新增");
});

test("peer updates preserve queued optimistic edits and those edits use the updated version", async t => {
  const left = harness(t), right = harness(t, { documents: left.documents, receipts: left.receipts });
  await Promise.all([left.archive.load(), right.archive.load()]);
  right.queue.setExternalBusy("hold", true);
  const pending = right.archive.mutate({ action: "create-label", clientId: childId, title: "本地待保存" });
  await left.archive.mutate({ action: "create-label", clientId: labelId, title: "另窗已保存" });
  assert.deepEqual(right.archive.data.value.labels.map(row => row.title), ["另窗已保存", "本地待保存"]);
  right.queue.setExternalBusy("hold", false);
  await pending;
  assert.equal(right.requests[0].version, 1);
  assert.equal(left.archive.data.value.version, 2);
  assert.equal(left.archive.data.value.labels.length, 2);
});

test("peer snapshots do not rewrite in-flight retry bytes or regress after a delayed receipt", async t => {
  const left = harness(t), right = harness(t, { documents: left.documents, receipts: left.receipts }), firstResponse = defer();
  await Promise.all([left.archive.load(), right.archive.load()]);
  left.api.changePersonalArchive = async payload => {
    left.requests.push(clone(payload));
    const result = left.commit(payload);
    return left.requests.length === 1 ? firstResponse.promise : result;
  };
  const pending = left.archive.mutate({ action: "create-label", clientId: labelId, title: "已保存响应丢失" });
  await right.archive.load({ force: true });
  await right.archive.mutate({ action: "rename-label", labelId, title: "另窗最新修改" });
  firstResponse.reject(new TypeError("Failed to fetch"));
  await pending;
  assert.equal(left.requests.length, 2);
  assert.deepEqual(left.requests[0], left.requests[1]);
  assert.equal(left.archive.data.value.version, 2);
  assert.equal(left.archive.data.value.labels[0].title, "另窗最新修改");
});

test("same-version peers and stale GETs cannot undo newer local permission redaction", async t => {
  const left = harness(t), right = harness(t, left), staleRead = defer();
  left.documents.get("me").records.push({ id: "ref", taskId: "42", labelId, status: "available", task: { content: "原内容" } });
  await Promise.all([left.archive.load(), right.archive.load()]);
  const old = clone(left.documents.get("me"));
  right.api.getPersonalArchive = () => staleRead.promise;
  const loading = right.archive.load({ force: true });
  await left.archive.mutate({ action: "create-label", clientId: labelId, title: "触发版本同步" });
  Object.assign(left.documents.get("me").records[0], { status: "unavailable", task: null });
  right.api.getPersonalArchive = async userId => ({ archive: clone(right.documents.get(userId)) });
  await right.archive.load({ force: true });
  staleRead.resolve({ archive: old });
  await loading;
  left.api.getPersonalArchive = async () => ({ archive: { ...old, version: 1 } });
  await left.archive.load({ force: true });
  assert.equal(right.archive.data.value.records[0].status, "unavailable");
  assert.equal(right.archive.data.value.records[0].task, null);
});

test("disposed panes stop receiving peer updates and cannot dispatch mutations", async t => {
  const left = harness(t), right = harness(t, left);
  await Promise.all([left.archive.load(), right.archive.load()]);
  assert.equal(right.archive.editable.value, true);
  right.scope.stop();
  await left.archive.mutate({ action: "create-label", clientId: labelId, title: "关闭后新增" });
  assert.equal(right.archive.data.value.version, 0);
  await assert.rejects(right.archive.mutate({ action: "rename-label", labelId, title: "已关闭" }), /不可编辑/);
  assert.equal(right.requests.length, 0);
});

test("an old in-flight write cannot restore an archive after a newer read denies access", async t => {
  const left = harness(t), right = harness(t, { documents: left.documents, receipts: left.receipts }), response = defer();
  await Promise.all([left.archive.load(), right.archive.load()]);
  let committed;
  right.api.changePersonalArchive = async payload => { committed = right.commit(payload); return response.promise; };
  const operation = observe(right.archive.mutate({ action: "create-label", clientId: labelId, title: "在途操作" }));
  right.api.getPersonalArchive = async () => { throw Object.assign(new Error("无权限"), { status: 403 }); };
  await right.archive.load({ force: true });
  await left.archive.load({ force: true });
  response.resolve(committed);
  await operation.done;
  await right.queue.whenIdle();
  assert.equal(operation.status, "rejected");
  assert.equal(right.archive.loaded.value, false);
  assert.equal(right.archive.data.value.labels.length, 0);
  assert.equal(right.archive.error.value, "无权限");
  assert.equal(right.queue.state().error, "");
});

test("continuous optimistic parent, child and rename use the latest committed version in order", async t => {
  const h = harness(t);
  await h.archive.load();
  h.queue.setExternalBusy("hold", true);
  const parent = h.archive.mutate({ action: "create-label", clientId: labelId, title: "父级" });
  const child = h.archive.mutate({ action: "create-label", clientId: childId, title: "下级", parentId: labelId });
  const rename = h.archive.mutate({ action: "rename-label", labelId, title: "改名父级" });
  assert.equal(h.requests.length, 0);
  assert.equal(h.archive.tree.value.children[2].title, "改名父级");
  assert.equal(h.archive.tree.value.children[2].children[0].title, "下级");
  h.queue.setExternalBusy("hold", false);
  await Promise.all([parent, child, rename]);
  assert.deepEqual(h.requests.map(row => row.version), [0, 1, 2]);
  assert.equal(new Set(h.requests.map(row => row.requestId)).size, 3);
  assert.equal(h.archive.data.value.version, 3);
  assert.equal(h.archive.data.value.labels.length, 2);
});

test("a lost commit response retries identical request bytes and creates one label", async t => {
  const h = harness(t);
  await h.archive.load();
  h.api.changePersonalArchive = async payload => {
    h.requests.push(clone(payload));
    const result = h.commit(payload);
    if (h.requests.length === 1) throw new TypeError("Failed to fetch");
    return result;
  };
  await h.archive.mutate({ action: "create-label", clientId: labelId, title: "一次" });
  assert.equal(h.requests.length, 2);
  assert.deepEqual(h.requests[0], h.requests[1]);
  assert.equal(h.archive.data.value.version, 1);
  assert.equal(h.archive.data.value.labels.length, 1);
});

test("permanent errors keep their explanation, retain the preview and block later writes until discarded", async t => {
  const h = harness(t);
  await h.archive.load();
  h.api.changePersonalArchive = async payload => {
    h.requests.push(clone(payload));
    throw Object.assign(new Error("归档标签已被其他窗口删除"), { status: 404 });
  };
  const first = observe(h.archive.mutate({ action: "create-label", clientId: labelId, title: "未保存" }));
  const second = observe(h.archive.mutate({ action: "create-label", clientId: childId, title: "排队" }));
  assert.equal(await h.queue.whenIdle(), false);
  await first.done;
  assert.equal(h.requests.length, 1);
  assert.equal(first.status, "rejected");
  assert.ok(first.error instanceof Error);
  assert.equal(first.error.message, "归档标签已被其他窗口删除");
  assert.equal(h.archive.error.value, first.error.message);
  assert.equal(h.archive.data.value.labels.length, 2);
  h.queue.discard();
  await second.done;
  await tick();
  assert.equal(second.status, "rejected");
  assert.deepEqual(h.archive.data.value.labels, []);
});

test("read responses from the previous owner cannot replace the new owner's archive", async t => {
  const h = harness(t), previous = defer();
  h.api.getPersonalArchive = userId => userId === "me" ? previous.promise
    : Promise.resolve({ archive: { ...initial("other"), version: 8 } });
  const loading = h.archive.load();
  h.owner.value = "other";
  await nextTick();
  await h.archive.load();
  previous.resolve({ archive: { ...initial("me"), version: 20 } });
  await loading;
  assert.equal(h.archive.data.value.ownerUserId, "other");
  assert.equal(h.archive.data.value.version, 8);
});

test("switching owner settles an in-flight mutation without overwriting or blocking the new context", async t => {
  const h = harness(t), response = defer();
  await h.archive.load();
  h.api.changePersonalArchive = async payload => {
    h.requests.push(clone(payload));
    return response.promise;
  };
  const operation = observe(h.archive.mutate({ action: "create-label", clientId: labelId, title: "原用户" }));
  h.owner.value = "other";
  await nextTick();
  await h.archive.load();
  response.resolve(h.commit(h.requests[0]));
  await h.queue.whenIdle();
  await tick();
  assert.notEqual(operation.status, "pending");
  assert.equal(h.archive.data.value.ownerUserId, "other");
  assert.equal(h.archive.data.value.version, 0);
  assert.equal(h.archive.error.value, "");
  assert.equal(h.queue.state().error, "");
});

test("queued operations from an old owner are cancelled without sending or poisoning the shared queue", async t => {
  const h = harness(t);
  await h.archive.load();
  h.queue.setExternalBusy("hold", true);
  const operation = observe(h.archive.mutate({ action: "create-label", clientId: labelId, title: "原用户" }));
  h.owner.value = "other";
  await nextTick();
  await h.archive.load();
  h.queue.setExternalBusy("hold", false);
  assert.equal(await h.queue.whenIdle(), true);
  await tick();
  assert.equal(operation.status, "rejected");
  assert.equal(h.requests.length, 0);
  assert.equal(h.archive.error.value, "");
});

test("a refresh that observes the in-flight commit does not duplicate its optimistic label", async t => {
  const h = harness(t), response = defer();
  await h.archive.load();
  let committed;
  h.api.changePersonalArchive = async payload => {
    committed = h.commit(payload);
    return response.promise;
  };
  const operation = h.archive.mutate({ action: "create-label", clientId: labelId, title: "一次" });
  await h.archive.load({ force: true });
  const visibleIds = h.archive.data.value.labels.map(label => label.id);
  response.resolve(committed);
  await operation;
  assert.deepEqual(visibleIds, [labelId]);
});

test("a delayed POST cannot regress a newer version already obtained by GET", async t => {
  const h = harness(t), response = defer();
  await h.archive.load();
  let committed;
  h.api.changePersonalArchive = async payload => { committed = h.commit(payload); return response.promise; };
  const operation = h.archive.mutate({ action: "create-label", clientId: labelId, title: "本窗口" });
  const document = h.documents.get("me");
  document.labels.push({ id: childId, title: "另一窗口", parentId: null, sortOrder: 1 });
  document.version++;
  await h.archive.load({ force: true });
  assert.equal(h.archive.data.value.version, 2);
  response.resolve(committed);
  await operation;
  assert.equal(h.archive.data.value.version, 2);
  assert.equal(h.archive.data.value.labels.length, 2);
});

test("delayed archive writes cannot regress a later read at an unchanged archive version", async t => {
  const h = harness(t), response = defer();
  h.documents.get("me").records.push({ id: "ref", taskId: "42", labelId, status: "available", task: { content: "旧标题" } });
  await h.archive.load();
  let committed;
  h.api.changePersonalArchive = async payload => { committed = h.commit(payload); return response.promise; };
  const operation = h.archive.mutate({ action: "create-label", clientId: labelId, title: "分类" });
  const document = h.documents.get("me");
  document.workspaceRevision = 2;
  document.records[0].task.content = "新标题";
  await h.archive.load({ force: true });
  response.resolve(committed);
  await operation;
  assert.equal(h.archive.data.value.records[0].task.content, "新标题");
});

test("old service is explicit and never displayed as an immutable snapshot", async t => {
  const h = harness(t);
  h.api.getPersonalArchive = async () => ({ archive: { version: 1, labels: [], records: [{ snapshot: { content: "旧内容" } }] } });
  await h.archive.load();
  assert.equal(h.archive.loaded.value, false);
  assert.match(h.archive.error.value, /快照服务待发布/);
  assert.equal(h.archive.data.value.records.length, 0);
});

test("a delayed folder response cannot restore access revoked by a later read", async t => {
  const h = harness(t), response = defer();
  h.documents.get("me").records.push({ id: "ref", taskId: "42", labelId, status: "available", task: { content: "原内容" } });
  await h.archive.load();
  let committed;
  h.api.changePersonalArchive = async payload => { committed = h.commit(payload); return response.promise; };
  const operation = h.archive.mutate({ action: "create-label", clientId: labelId, title: "分类" });
  Object.assign(h.documents.get("me").records[0], { status: "unavailable", task: null });
  await h.archive.load({ force: true });
  response.resolve(committed); await operation;
  assert.equal(h.archive.data.value.records[0].status, "unavailable");
  assert.equal(h.archive.data.value.records[0].task, null);
});

test("payloads are frozen at enqueue time even when the caller edits its original object", async t => {
  const h = harness(t);
  await h.archive.load();
  h.queue.setExternalBusy("hold", true);
  const payload = { action: "create-label", clientId: labelId, title: "确认内容" };
  const operation = h.archive.mutate(payload);
  payload.title = "后来的输入";
  h.queue.setExternalBusy("hold", false);
  await operation;
  assert.equal(h.requests[0].title, "确认内容");
});

test("a newer in-flight refresh remains usable after an earlier POST response arrives", async t => {
  const h = harness(t), response = defer(), refreshed = defer();
  await h.archive.load();
  let committed;
  h.api.changePersonalArchive = async payload => { committed = h.commit(payload); return response.promise; };
  const operation = h.archive.mutate({ action: "create-label", clientId: labelId, title: "本窗口" });
  h.api.getPersonalArchive = () => refreshed.promise;
  const load = h.archive.load({ force: true });
  response.resolve(committed);
  await operation;
  assert.equal(h.archive.loading.value, true);
  refreshed.resolve({ archive: { ...committed.archive, version: 2,
    labels: [...committed.archive.labels, { id: childId, title: "另一个窗口", parentId: null, sortOrder: 1 }] } });
  await load;
  assert.equal(h.archive.data.value.version, 2);
  assert.equal(h.archive.data.value.labels.length, 2);
  assert.equal(h.archive.loading.value, false);
});

test("failed old-owner operations stay cancelled even after switching back before retry", async t => {
  const h = harness(t);
  await h.archive.load();
  h.api.changePersonalArchive = async payload => {
    h.requests.push(clone(payload));
    throw Object.assign(new Error("拒绝修改"), { status: 403 });
  };
  const operation = observe(h.archive.mutate({ action: "create-label", clientId: labelId, title: "过期操作" }));
  await h.queue.whenIdle();
  await operation.done;
  h.owner.value = "other";
  h.owner.value = "me";
  await h.archive.load();
  await h.queue.retry();
  assert.equal(h.requests.length, 1);
  assert.equal(h.queue.state().pendingCount, 0);
  assert.equal(h.archive.error.value, "");
  assert.deepEqual(h.archive.data.value.labels, []);
});

test("late errors after an identity change neither retry nor leak into the new archive", async t => {
  const h = harness(t), response = defer();
  await h.archive.load();
  h.api.changePersonalArchive = async payload => { h.requests.push(clone(payload)); return response.promise; };
  const operation = observe(h.archive.mutate({ action: "create-label", clientId: labelId, title: "旧身份" }));
  h.identity.value = "session-2";
  await h.archive.load();
  response.reject(new TypeError("Failed to fetch"));
  assert.equal(await h.queue.whenIdle(), true);
  await operation.done;
  assert.equal(operation.status, "rejected");
  assert.equal(h.requests.length, 1);
  assert.equal(h.archive.error.value, "");
  assert.deepEqual(h.archive.data.value.labels, []);
});
