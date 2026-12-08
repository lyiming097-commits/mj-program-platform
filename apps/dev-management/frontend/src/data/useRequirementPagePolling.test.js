import assert from "node:assert/strict";
import test from "node:test";

import {
  createRequirementPagePollingController,
  REQUIREMENT_POLL_INTERVAL_MS,
} from "./useRequirementPagePolling.js";

function deferred() {
  let resolve;
  const promise = new Promise((onResolve) => { resolve = onResolve; });
  return { promise, resolve };
}

function fakeDocument() {
  const listeners = new Set();
  return {
    visibilityState: "visible",
    addEventListener(event, listener) {
      if (event === "visibilitychange") listeners.add(listener);
    },
    removeEventListener(event, listener) {
      if (event === "visibilitychange") listeners.delete(listener);
    },
    setVisibility(value) {
      this.visibilityState = value;
      listeners.forEach((listener) => listener());
    },
    listenerCount: () => listeners.size,
  };
}

function fakeTimers() {
  let nextId = 0;
  const timers = new Map();
  return {
    setTimer(callback, delay) {
      const id = ++nextId;
      timers.set(id, { callback, delay });
      return id;
    },
    clearTimer(id) { timers.delete(id); },
    entries: () => [...timers.entries()],
  };
}

test("requirements poll immediately on activation and then 60 seconds after completion", async () => {
  let active = false;
  let initialCalls = 0;
  let refreshCalls = 0;
  const timers = fakeTimers();
  const controller = createRequirementPagePollingController({
    isActive: () => active,
    initialRefresh: async () => { initialCalls += 1; },
    refresh: async () => { refreshCalls += 1; },
    setTimer: timers.setTimer,
    clearTimer: timers.clearTimer,
  });
  controller.start();

  assert.equal(await controller.request(), false);
  active = true;
  await controller.handleActiveChange(true);
  assert.equal(initialCalls, 1);
  assert.equal(refreshCalls, 0);
  assert.equal(timers.entries()[0][1].delay, REQUIREMENT_POLL_INTERVAL_MS);

  active = false;
  await controller.handleActiveChange(false);
  assert.equal(timers.entries().length, 0);
  active = true;
  await controller.handleActiveChange(true);
  assert.equal(refreshCalls, 1);
  controller.stop();
});

test("requirements polling pauses while hidden and refreshes immediately when visible", async () => {
  const documentRef = fakeDocument();
  const timers = fakeTimers();
  let refreshCalls = 0;
  const controller = createRequirementPagePollingController({
    isActive: () => true,
    initialRefresh: async () => {},
    refresh: async () => { refreshCalls += 1; },
    documentRef,
    setTimer: timers.setTimer,
    clearTimer: timers.clearTimer,
  });
  controller.start();
  await controller.request();

  documentRef.setVisibility("hidden");
  assert.equal(timers.entries().length, 0);
  documentRef.setVisibility("visible");
  await Promise.resolve();
  await Promise.resolve();
  assert.equal(refreshCalls, 1);
  controller.stop();
  assert.equal(documentRef.listenerCount(), 0);
});

test("requirements polling coalesces overlapping refreshes and keeps scheduling after failure", async () => {
  const request = deferred();
  const timers = fakeTimers();
  let calls = 0;
  const controller = createRequirementPagePollingController({
    isActive: () => true,
    initialRefresh: () => {
      calls += 1;
      return request.promise;
    },
    refresh: async () => { throw new Error("temporary failure"); },
    setTimer: timers.setTimer,
    clearTimer: timers.clearTimer,
  });
  controller.start();

  const first = controller.request();
  const duplicate = controller.request();
  assert.equal(first, duplicate);
  await Promise.resolve();
  assert.equal(calls, 1);
  request.resolve(true);
  await first;
  await assert.rejects(controller.request(), /temporary failure/);
  assert.equal(timers.entries().length, 1);
  controller.stop();
});
