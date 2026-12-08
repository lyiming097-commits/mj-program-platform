import assert from "node:assert/strict";
import test from "node:test";
import { createTaskProcessReadState } from "./taskProcessReadState.js";

const summary = (unreadCount, readProcessId = "0", latestProcessId = "3") => ({ eligible: true, unreadCount,
  readProcessId, latestProcessId, readHistoryId: "0", latestHistoryId: "0" });

test("mark-all is shared, identity-isolated and ignores stale snapshots even with newer task versions", async () => {
  let identity = "a";
  const store = createTaskProcessReadState(() => identity, async (id) => ({ taskId: id, processReadState: summary(0, "3") }));
  const task = { id: "1", version: 1, processReadState: summary(3) };
  store.observe(task.id, task.processReadState, 1);
  await store.mark(task, { processId: "3", historyId: "0" });
  assert.equal(store.get(task).unreadCount, 0);
  assert.equal(store.get({ ...task, id: "reference", taskId: "1" }).unreadCount, 0);
  store.observe("1", summary(3), 2);
  assert.equal(store.get({ ...task, version: 2 }).unreadCount, 0);
  store.observe("1", summary(1, "3", "4"), 2);
  assert.equal(store.get(task).unreadCount, 1);
  identity = "b";
  assert.equal(store.get(task).unreadCount, 3);
});

test("failed and delayed requests preserve unread state and do not cross sessions", async () => {
  let identity = "a", release, fail = true;
  const store = createTaskProcessReadState(() => identity, async (id) => {
    if (fail) throw new Error("保存失败");
    await new Promise((resolve) => { release = resolve; });
    return { taskId: id, processReadState: summary(0, "3") };
  });
  const task = { id: "1", version: 1, processReadState: summary(3) };
  await assert.rejects(store.mark(task, {}));
  assert.equal(store.get(task).unreadCount, 3);
  assert.equal(store.pending(task), false);
  fail = false;
  const saving = store.mark(task, {});
  assert.equal(store.pending(task), true);
  identity = "b";
  release(); await saving;
  assert.equal(store.get(task).unreadCount, 3);
});
