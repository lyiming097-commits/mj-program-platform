import assert from "node:assert/strict";
import test from "node:test";

import {
  createProductCatalogPoller,
  DEFAULT_POLL_INTERVAL_MS,
} from "./useProductCatalogPolling.js";

function deferred() {
  let resolve;
  const promise = new Promise((onResolve) => {
    resolve = onResolve;
  });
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
    clearTimer(id) {
      timers.delete(id);
    },
    entries: () => [...timers.entries()],
  };
}

test("catalog poller checks immediately and schedules from request completion", async () => {
  const documentRef = fakeDocument();
  const timers = fakeTimers();
  const generations = [];
  let checks = 0;
  const poller = createProductCatalogPoller({
    documentRef,
    setTimer: timers.setTimer,
    clearTimer: timers.clearTimer,
    fetchMeta: async () => ({ generation: `g${++checks}` }),
    onMeta: async (meta) => generations.push(meta.generation),
  });

  await poller.start();
  assert.deepEqual(generations, ["g1"]);
  assert.equal(documentRef.listenerCount(), 1);
  assert.equal(timers.entries().length, 1);
  assert.equal(timers.entries()[0][1].delay, DEFAULT_POLL_INTERVAL_MS);

  poller.stop();
  assert.equal(timers.entries().length, 0);
  assert.equal(documentRef.listenerCount(), 0);
});

test("catalog poller pauses while hidden and checks immediately when visible", async () => {
  const documentRef = fakeDocument();
  const timers = fakeTimers();
  let checks = 0;
  const poller = createProductCatalogPoller({
    documentRef,
    setTimer: timers.setTimer,
    clearTimer: timers.clearTimer,
    fetchMeta: async () => ({ generation: `g${++checks}` }),
    onMeta: async () => true,
  });

  await poller.start();
  documentRef.setVisibility("hidden");
  assert.equal(timers.entries().length, 0);
  documentRef.setVisibility("visible");
  await Promise.resolve();
  await Promise.resolve();
  assert.equal(checks, 2);

  poller.stop();
});

test("catalog poller coalesces overlapping checks", async () => {
  const documentRef = fakeDocument();
  const timers = fakeTimers();
  const request = deferred();
  let checks = 0;
  const poller = createProductCatalogPoller({
    documentRef,
    setTimer: timers.setTimer,
    clearTimer: timers.clearTimer,
    fetchMeta: () => {
      checks += 1;
      return request.promise;
    },
    onMeta: async () => true,
  });

  const initial = poller.start();
  const duplicate = poller.checkNow();
  await Promise.resolve();
  assert.equal(checks, 1);
  request.resolve({ generation: "g1" });
  await Promise.all([initial, duplicate]);
  assert.equal(checks, 1);
  assert.equal(timers.entries().length, 1);

  poller.stop();
});

test("catalog poller keeps scheduling after a failed check", async () => {
  const documentRef = fakeDocument();
  const timers = fakeTimers();
  let checks = 0;
  let published = 0;
  const poller = createProductCatalogPoller({
    documentRef,
    setTimer: timers.setTimer,
    clearTimer: timers.clearTimer,
    fetchMeta: async () => {
      checks += 1;
      if (checks === 1) throw new Error("temporary failure");
      return { generation: "g1" };
    },
    onMeta: async () => {
      published += 1;
    },
  });

  await poller.start();
  assert.equal(published, 0);
  assert.equal(timers.entries().length, 1);
  await poller.checkNow();
  assert.equal(checks, 2);
  assert.equal(published, 1);
  assert.equal(timers.entries().length, 1);

  poller.stop();
});
