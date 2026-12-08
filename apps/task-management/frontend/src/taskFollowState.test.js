import assert from "node:assert/strict";
import test from "node:test";
import { createTaskFollowState } from "./taskFollowState.js";

test("following is immediate, shared by references, and cannot leak across identities", async () => {
  let resolve;
  let calls = 0;
  const store = createTaskFollowState(async (taskId, followed) => {
    calls += 1;
    await new Promise((done) => { resolve = done; });
    return { taskId, isFollowed: followed };
  });
  const task = { id: "1", isFollowed: false };
  const pending = store.toggle("me", task);
  assert.deepEqual(store.get("me", { id: "node2", taskId: "1" }), { followed: true, pending: true });
  assert.deepEqual(store.get("other", task), { followed: false, pending: false });
  await store.toggle("me", task);
  assert.equal(calls, 1);
  resolve();
  await pending;
  assert.deepEqual(store.get("me", task), { followed: true, pending: false }, "late unchanged task reads cannot revert the star");
  assert.equal(store.get("other", task).followed, false);
});

test("failed writes and malformed responses restore the prior state", async () => {
  for (const response of [null, { taskId: "another", isFollowed: false }]) {
    const store = createTaskFollowState(async () => {
      if (!response) throw new Error("保存失败");
      return response;
    });
    const task = { id: "1", isFollowed: true };
    await assert.rejects(store.toggle("me", task));
    assert.deepEqual(store.get("me", task), { followed: true, pending: false });
  }
});

test("fresh reads reconcile another client's follow change without accepting pre-write responses", async () => {
  let release;
  const store = createTaskFollowState(async (taskId, isFollowed) => {
    await new Promise(resolve => { release = resolve; });
    return { taskId, isFollowed };
  });
  const task = { id: "1", isFollowed: false };
  const oldRead = store.beginRead();
  const saving = store.toggle("me", task);
  const duringWrite = store.beginRead();
  release(); await saving;
  store.observe("me", task, oldRead);
  store.observe("me", task, duringWrite);
  assert.equal(store.get("me", task).followed, true);
  const newerRead = store.beginRead();
  store.observe("me", task, newerRead);
  assert.equal(store.get("me", task).followed, false, "another client cancelled follow");
  store.observe("me", { ...task, isFollowed: true }, oldRead);
  assert.equal(store.get("me", task).followed, false);
});
