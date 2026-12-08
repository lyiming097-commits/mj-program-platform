import assert from "node:assert/strict";
import test from "node:test";
import { createTextMindMapSessions } from "./textMindMapSessions.js";

const documentRow = (id) => ({ id, title: id, revision: 1, sortOrder: 1024,
  document: { schemaVersion: 1, rootId: `${id}-root`, nodes: [{ id: `${id}-root`, parentId: "", text: "原文" }] } });
function createStore(options = {}) {
  return createTextMindMapSessions({ identity: "user", draftIdentity: "tab", storage: async () => null,
    readPreference: (_identity, _key, fallback) => fallback, writePreference: () => {}, ...options });
}

test("disposing while branch-side capability is loading never sends the old document", async () => {
  let releaseCapability, writes = 0;
  const drafts = [];
  const store = createStore({ storage: async (_identity, _id, draft) => { drafts.push(draft); return null; },
    get: async url => url.endsWith("/a") ? { item: documentRow("a") }
      : new Promise(resolve => { releaseCapability = resolve; }),
    put: async () => { writes++; return { revision: 2 }; } });
  const record = await store.load("a");
  record.current.value = { ...record.current.value, document: { ...record.current.value.document, schemaVersion: 2 } };
  store.publish(record);
  const saving = store.flush("a");
  while (!releaseCapability) await new Promise(resolve => setImmediate(resolve));
  store.dispose();
  releaseCapability({ capabilities: { branchSides: true } });
  assert.equal(await saving, false);
  assert.equal(writes, 0);
  assert.equal(record.current.value.revision, 1);
  assert.equal(drafts.at(-1).latest.document.schemaVersion, 2, "the old identity's draft remains recoverable");
});

test("two panes share one loaded document and serialize edits made during a save", async () => {
  let reads = 0, release, writes = [];
  const store = createStore({ get: async () => { reads++; return { item: documentRow("a") }; },
    put: async (_url, payload) => {
      writes.push(payload);
      if (writes.length === 1) await new Promise((resolve) => { release = resolve; });
      return { revision: payload.revision + 1 };
    } });
  try {
    const [left, right] = await Promise.all([store.load("a"), store.load("a")]);
    assert.equal(reads, 1);
    assert.equal(left, right);
    left.current.value = { ...left.current.value, title: "左侧编辑" }; store.publish(left);
    const saving = store.flush("a");
    while (!release) await new Promise((resolve) => setImmediate(resolve));
    right.current.value = { ...right.current.value, document: { ...right.current.value.document,
      nodes: [{ ...right.current.value.document.nodes[0], text: "右侧后续输入" }] } };
    store.publish(right);
    assert.equal(store.dirty.value, true); assert.equal(store.busy.value, true);
    release(); assert.equal(await saving, true);
    assert.deepEqual(writes.map((row) => row.revision), [1, 2]);
    assert.equal(writes[1].title, "左侧编辑");
    assert.equal(writes[1].document.nodes[0].text, "右侧后续输入");
    assert.equal(left.current.value.revision, 3); assert.equal(store.dirty.value, false);
  } finally { store.dispose(); }
});

test("a failed save in either pane stays dirty and is not cleared by another pane", async () => {
  const store = createStore({ get: async (url) => ({ item: documentRow(url.split("/").at(-1)) }),
    put: async (url, payload) => {
      if (url.endsWith("/a")) throw Object.assign(new Error("真实版本冲突"), { status: 409 });
      return { revision: payload.revision + 1 };
    } });
  try {
    const [left, right] = await Promise.all([store.load("a"), store.load("b")]);
    for (const record of [left, right]) { record.current.value = { ...record.current.value, title: "未保存内容" }; store.publish(record); }
    assert.equal(await store.flush(), false);
    assert.equal(right.state.value.dirty, false); assert.equal(store.dirty.value, true);
    assert.equal(store.statusText.value, "保存失败，草稿已保留");
    store.prune(); assert.equal(store.sessions.has("a"), true);
    await store.discard(); assert.equal(store.dirty.value, false);
  } finally { store.dispose(); }
});
