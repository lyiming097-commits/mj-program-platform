import assert from "node:assert/strict";
import test from "node:test";
import { addTextNode, canvasTextTree, copyTextBranches, deleteTextNodes, moveTextNodes, nextTextMindMapTitle, pasteTextBranches, selectedRoots, textNodeSide } from "./textMindMap.js";
import { createTextMindMapSaver, retryTextMindMapOperation } from "./textMindMapSaver.js";

test("lifecycle retries stop after leaving and preserve the exact operation on transient failures", async () => {
  let active = true, releaseRetry, writes = [];
  const payload = { operationId: "same-operation", revision: 7, action: "delete" };
  const operation = retryTextMindMapOperation({ payload, isActive: () => active,
    retryDelay: () => new Promise(resolve => { releaseRetry = resolve; }),
    send: async request => { writes.push(request); throw Object.assign(new Error("临时故障"), { status: 503 }); } });
  while (!releaseRetry) await new Promise(resolve => setImmediate(resolve));
  active = false; releaseRetry();
  assert.equal(await operation, null);
  assert.equal(writes.length, 1, "leaving during the retry delay must not send another delete");

  writes = [];
  const result = await retryTextMindMapOperation({ payload, retryDelay: async () => {},
    send: async request => {
      writes.push(structuredClone(request));
      request.revision = 999;
      if (writes.length === 1) throw new TypeError("Failed to fetch");
      return { revision: 8 };
    } });
  assert.deepEqual(writes, [payload, payload]);
  assert.deepEqual(result, { revision: 8 });
});

test("leaving during a lifecycle request prevents retries but does not suppress a committed response", async () => {
  let active = true, rejectWrite, writes = 0, waits = 0;
  const operation = retryTextMindMapOperation({ payload: { action: "restore" }, isActive: () => active,
    retryDelay: async () => { waits++; }, send: async () => {
      writes++; return new Promise((_resolve, reject) => { rejectWrite = reject; });
    } });
  active = false; rejectWrite(new TypeError("Failed to fetch"));
  assert.equal(await operation, null);
  assert.equal(writes, 1); assert.equal(waits, 0);
  let resolveWrite;
  active = true;
  const saved = retryTextMindMapOperation({ payload: { action: "delete" }, isActive: () => active,
    send: () => new Promise(resolve => { resolveWrite = resolve; }) });
  active = false; resolveWrite({ revision: 8 });
  assert.deepEqual(await saved, { revision: 8 });
});

const document = { schemaVersion: 1, rootId: "r", nodes: [
  { id: "r", parentId: "", text: "会议" }, { id: "a", parentId: "r", text: "重复" },
  { id: "b", parentId: "a", text: "下级" }, { id: "c", parentId: "r", text: "重复" },
] };
const initial = { id: "doc", title: "我的记录", sortOrder: 1024, revision: 1, document };
const modified = (text) => ({ ...initial, title: text });
const deferred = () => { let resolve; const promise = new Promise((done) => { resolve = done; }); return { resolve, promise }; };

test("numbered map names use the largest active number, ignoring deleted and custom names", () => {
  assert.equal(nextTextMindMapTitle([]), "脑图1");
  assert.equal(nextTextMindMapTitle([{ title: "脑图1" }, { title: "脑图2" }, { title: "脑图3", deleted: true }]), "脑图3");
  assert.equal(nextTextMindMapTitle([{ title: "脑图1" }, { title: "脑图3" }]), "脑图4");
  assert.equal(nextTextMindMapTitle([{ title: "脑图9" }, { title: "脑图10" }, { title: "脑图99（副本）" }, { title: "项目2026" }]), "脑图11");
});

test("move multiple branches as a block, prune selected descendants, reject cycles", () => {
  assert.deepEqual(selectedRoots(document, ["b", "a", "c"]), ["a", "c"]);
  const moved = moveTextNodes(document, ["a", "b"], "c");
  assert.equal(moved.document.nodes.find((node) => node.id === "a").parentId, "c");
  assert.equal(moved.document.nodes.find((node) => node.id === "b").parentId, "a");
  assert.throws(() => moveTextNodes(document, ["a"], "b"), /下级/);
  assert.throws(() => moveTextNodes(document, ["a"], "r", "before"), /根节点/);
  assert.deepEqual(document.nodes.map((node) => node.parentId), ["", "r", "a", "r"]);
});

test("copy is fully independent and delete includes descendants but never root", () => {
  const clip = copyTextBranches(document, ["a", "b"]);
  const result = pasteTextBranches(document, clip, "c");
  assert.equal(result.document.nodes.length, 6);
  const copiedRoot = result.document.nodes.find((node) => node.id === result.ids[0]);
  assert.equal(copiedRoot.parentId, "c");
  assert.equal(result.document.nodes.at(-1).parentId, copiedRoot.id);
  assert.equal(canvasTextTree(result.document, "map").children[1].children.length, 1);
  assert.deepEqual(deleteTextNodes(document, ["a", "b"]).nodes.map((node) => node.id), ["r", "c"]);
  assert.deepEqual(deleteTextNodes(document, ["r"]), document);
});

test("insert parent preserves existing child tree; root Enter creates a child", () => {
  const result = addTextNode(document, "a", "parent");
  assert.equal(result.document.nodes.find((node) => node.id === "a").parentId, result.id);
  assert.equal(result.document.nodes.find((node) => node.id === "b").parentId, "a");
  assert.equal(addTextNode(document, "r", "sibling").parentId, "r");
});

test("root side moves preserve branch identities, support same-parent switching and inherit destination direction", () => {
  const left = moveTextNodes(document, ["a", "b"], "r", "inside", "left").document;
  assert.equal(left.schemaVersion, 2);
  assert.equal(textNodeSide(left, "b"), "left");
  assert.equal(textNodeSide(left, "c"), "right");
  assert.equal(left.nodes.length, document.nodes.length);
  assert.equal(left.nodes.find((node) => node.id === "b").parentId, "a");
  const right = moveTextNodes(left, ["a"], "r", "inside", "right").document;
  assert.equal(textNodeSide(right, "b"), "right");
  const nested = moveTextNodes(left, ["a"], "c").document;
  assert.equal(textNodeSide(nested, "b"), "right", "target ancestry overrides stale nested side preferences");
  const reordered = moveTextNodes(left, ["c"], "a", "before").document;
  assert.equal(textNodeSide(reordered, "c"), "left", "root-level reordering joins the target side");
  const multiple = moveTextNodes(document, ["a", "b", "c"], "r", "inside", "left").document;
  assert.equal(multiple.nodes.filter((node) => node.parentId === "r").length, 2);
  assert.equal(textNodeSide(multiple, "b"), "left");
  assert.equal(textNodeSide(multiple, "c"), "left");
  assert.throws(() => moveTextNodes(left, ["a"], "b", "inside", "right"), /下级/);
});

test("insertions and independent copies retain branch direction and support legacy documents", () => {
  const left = moveTextNodes(document, ["a"], "r", "inside", "left").document;
  for (const relation of ["sibling", "parent"]) {
    const added = addTextNode(left, "a", relation);
    assert.equal(textNodeSide(added.document, added.id), "left");
    assert.equal(textNodeSide(added.document, "b"), "left");
  }
  const copied = pasteTextBranches(document, copyTextBranches(left, ["b"]), "r");
  assert.equal(copied.document.schemaVersion, 2);
  assert.equal(textNodeSide(copied.document, copied.ids[0]), "left");
  assert.notEqual(copied.ids[0], "b");
  const nestedCopy = pasteTextBranches(left, copyTextBranches(left, ["a"]), "c");
  assert.equal(textNodeSide(nestedCopy.document, nestedCopy.ids[0]), "right");
  assert.equal(pasteTextBranches(document, copyTextBranches(document, ["a"]), "c").document.schemaVersion, 1);
});

test("continuous edits coalesce while one write is in flight, without losing next edits", async () => {
  const gate = deferred(), calls = [], states = [], cache = [];
  const saver = createTextMindMapSaver({ initial, debounceMs: 100000, persist: async (value) => cache.push(value), onState: (value) => states.push(value),
    send: async (value) => { calls.push(value); if (calls.length === 1) await gate.promise; return { revision: value.revision + 1 }; } });
  saver.update(modified("第一次"));
  const flushing = saver.flush();
  await new Promise(setImmediate);
  saver.update(modified("第二次")); saver.update(modified("第三次"));
  gate.resolve();
  assert.equal(await flushing, true);
  assert.deepEqual(calls.map((value) => [value.title, value.revision]), [["第一次", 1], ["第三次", 2]]);
  assert.equal(saver.state().dirty, false);
  assert.equal(cache.at(-1), null);
  saver.dispose();
});

test("retry preserves exact request; restored uncertain operation replays before newer draft", async () => {
  let draft, attempts = 0;
  const calls = [];
  const saver = createTextMindMapSaver({ initial, debounceMs: 100000, persist: async (value) => { draft = value; }, retryDelay: async () => {},
    send: async (value) => { calls.push(value); attempts += 1; throw Object.assign(new Error("网络断开"), { status: 503 }); } });
  saver.update(modified("未确认写入"));
  assert.equal(await saver.flush(), false);
  assert.equal(attempts, 4);
  assert.ok(calls.every((value) => JSON.stringify(value) === JSON.stringify(calls[0])));
  saver.update(modified("断网后继续输入"));
  await new Promise(setImmediate);
  saver.dispose();
  const restoredCalls = [];
  const restored = createTextMindMapSaver({ initial: { ...initial, revision: 2 }, recovered: draft,
    persist: async () => {}, send: async (value) => { restoredCalls.push(value); return { revision: value.revision + 1 }; } });
  assert.equal(await restored.flush(), true);
  assert.equal(restoredCalls[0].operationId, calls[0].operationId);
  assert.deepEqual(restoredCalls.map((value) => [value.title, value.revision]), [["未确认写入", 1], ["断网后继续输入", 2]]);
  restored.dispose();
});

test("version conflict pauses without retry or discarding edits", async () => {
  let calls = 0, draft;
  const saver = createTextMindMapSaver({ initial, debounceMs: 100000, persist: async (value) => { draft = value; },
    send: async () => { calls += 1; throw Object.assign(new Error("版本冲突"), { status: 409 }); } });
  saver.update(modified("我的修改"));
  assert.equal(await saver.flush(), false);
  assert.equal(calls, 1);
  assert.equal(draft.latest.title, "我的修改");
  assert.equal(saver.state().dirty, true);
  assert.equal(await saver.flush(), false);
  assert.equal(calls, 1);
  saver.dispose();
});

test("first document is saved and a failing local cache cannot pretend cloud was saved", async () => {
  let calls = 0;
  const saver = createTextMindMapSaver({ initial: { ...initial, revision: 0 },
    persist: async () => { throw new Error("quota"); }, send: async () => { calls += 1; return { revision: 1 }; } });
  assert.equal(saver.state().dirty, true);
  assert.equal(await saver.flush(), true);
  assert.equal(calls, 1);
  assert.ok(saver.state().cacheError);
  saver.dispose();
});
