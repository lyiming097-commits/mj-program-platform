import test from "node:test";
import assert from "node:assert/strict";
import { createTaskMapLocalEdits, projectMapEdits } from "./taskMapLocalEdits.js";
import { createTaskSaveQueue } from "./taskSaveQueue.js";

const tick = () => new Promise(resolve => setImmediate(resolve));
const initial = () => ({ id: "map", revision: 1, canManage: true, scope: "company", kind: "tree",
  document: { rootId: "root", nodes: [{ id: "root", parentId: "", type: "text", text: "根" },
    { id: "task", parentId: "root", type: "task", taskId: "1" }] } });
const add = (id, targetId = "root") => ({ action: "create-text", id, text: id, targetId, placement: "inside" });
function fixture() {
  let map = initial(), actor = "me";
  const waits = [], requests = [], sends = [], snapshots = [];
  const queue = createTaskSaveQueue({ retryDelay: async () => {} });
  const edits = createTaskMapLocalEdits({ queue, identity: () => actor, uuid: () => "uuid",
    delay: () => new Promise(resolve => waits.push(resolve)), send: async request => {
      requests.push(request);
      await new Promise((resolve, reject) => sends.push({ resolve, reject }));
      assert.equal(request.mapVersions.map, map.revision);
      map = { ...projectMapEdits(map, request.edits), revision: map.revision + 1 };
      return { taskMapDocuments: [structuredClone(map)], mapVersions: { map: map.revision }, revision: String(map.revision) };
    } });
  edits.subscribe(value => snapshots.push(value));
  return { edits, queue, waits, requests, sends, snapshots, map: () => map, actor: value => { actor = value; } };
}

test("rapid creates, rename and moves share one batch with stable identities", async () => {
  const f = fixture();
  f.edits.enqueue(f.map(), add("parent"));
  f.edits.enqueue(f.snapshots.at(-1), add("child", "parent"));
  f.edits.enqueue(f.snapshots.at(-1), { action: "rename-text", id: "parent", text: "修改" });
  f.edits.enqueue(f.snapshots.at(-1), { action: "move", nodeIds: ["child"], targetId: "task", placement: "inside" });
  assert.equal(f.queue.state().pendingCount, 1);
  assert.equal(f.requests.length, 0);
  assert.equal(f.snapshots.at(-1).document.nodes.find(row => row.id === "child").parentId, "task");
  f.waits.shift()(); await tick();
  f.sends.shift().resolve(); assert.equal(await f.queue.whenIdle(), true);
  assert.equal(f.requests.length, 1);
  assert.equal(f.map().document.nodes.find(row => row.id === "parent").text, "修改");
});

test("in-flight response cannot replace subsequent edits", async () => {
  const f = fixture();
  f.edits.enqueue(f.map(), add("parent")); f.waits.shift()(); await tick();
  f.edits.enqueue(f.snapshots.at(-1), add("child", "parent"));
  f.sends.shift().resolve(); await tick();
  assert.equal(f.snapshots.at(-1).document.nodes.find(row => row.id === "child").parentId, "parent");
  f.waits.shift()(); await tick(); f.sends.shift().resolve();
  assert.equal(await f.queue.whenIdle(), true);
  assert.equal(f.requests[1].mapVersions.map, 2);
});

test("network retries use identical frozen payload; conflicts preserve the projection", async () => {
  const f = fixture();
  f.edits.enqueue(f.map(), add("parent")); f.waits.shift()(); await tick();
  f.sends.shift().reject(Object.assign(new Error("offline"), { status: 503 })); await tick();
  assert.deepEqual(f.requests[1], f.requests[0]);
  f.sends.shift().reject(Object.assign(new Error("other writer"), { status: 409 }));
  assert.equal(await f.queue.whenIdle(), false);
  f.edits.observe([{ ...initial(), revision: 5 }]);
  assert.equal(f.edits.project(initial()).revision, 1, "a background read cannot silently rebase local changes");
  assert.ok(f.snapshots.at(-1).document.nodes.some(row => row.id === "parent"));
  f.queue.discard();
  assert.equal(f.snapshots.at(-1).document.nodes.length, 2);
});

test("batches do not merge across another queued business action", async () => {
  const f = fixture();
  f.edits.enqueue(f.map(), add("a"));
  f.queue.enqueueOperation({ kind: "structure", run: async () => { assert.equal(f.requests.length, 1); } });
  f.edits.enqueue(f.snapshots.at(-1), add("b"));
  assert.equal(f.queue.state().pendingCount, 3);
  f.waits.shift()(); await tick(); f.sends.shift().resolve(); await tick();
  f.waits.shift()(); await tick(); f.sends.shift().resolve();
  assert.equal(await f.queue.whenIdle(), true);
  assert.equal(f.requests.length, 2);
});

test("identity changes do not publish an old response", async () => {
  const f = fixture(); f.edits.enqueue(f.map(), add("a"));
  f.waits.shift()(); await tick(); const count = f.snapshots.length;
  f.actor("other"); f.queue.reset(); f.sends.shift().resolve(); await tick();
  assert.equal(f.snapshots.length, count);
  assert.equal(f.edits.project(initial()).document.nodes.length, 2);
});

test("discard removes dependent unsaved batches together", async () => {
  const f = fixture(); f.edits.enqueue(f.map(), add("parent"));
  f.waits.shift()(); await tick();
  f.edits.enqueue(f.snapshots.at(-1), add("child", "parent"));
  f.sends.shift().reject(Object.assign(new Error("permission changed"), { status: 403 }));
  assert.equal(await f.queue.whenIdle(), false);
  assert.equal(f.queue.discard(), true);
  assert.deepEqual(f.snapshots.at(-1).document.nodes, initial().document.nodes);
});

test("projection rejects cycles and task renaming without changing its input", () => {
  const map = initial(), original = structuredClone(map);
  assert.throws(() => projectMapEdits(map, [{ action: "rename-text", id: "task", text: "bad" }]));
  assert.throws(() => projectMapEdits(map, [add("a"), add("b", "a"),
    { action: "move", nodeIds: ["a"], targetId: "b", placement: "inside" }]));
  assert.deepEqual(map, original);
});
