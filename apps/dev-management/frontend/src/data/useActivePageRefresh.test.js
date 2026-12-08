import assert from "node:assert/strict";
import test from "node:test";
import { effectScope, nextTick, ref } from "vue";

import { createActiveRefreshController, useActivePageRefresh } from "./useActivePageRefresh.js";

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((promiseResolve, promiseReject) => {
    resolve = promiseResolve;
    reject = promiseReject;
  });
  return { promise, reject, resolve };
}

test("active refresh waits for first activation and marks later visits as background refreshes", async () => {
  let active = false;
  const calls = [];
  const controller = createActiveRefreshController(
    () => active,
    async (context) => calls.push(context),
  );

  assert.equal(await controller.request(), false);
  assert.deepEqual(calls, []);

  active = true;
  await controller.request();
  active = false;
  assert.equal(await controller.request(), false);
  active = true;
  await controller.request();

  assert.deepEqual(calls, [{ initial: true }, { initial: false }]);
});

test("active page refresh runs automatically on each entry and stops with its Vue scope", async () => {
  const active = ref(false);
  const calls = [];
  const scope = effectScope();
  scope.run(() => useActivePageRefresh(
    () => active.value,
    async (context) => calls.push(context),
  ));

  await nextTick();
  assert.deepEqual(calls, []);
  active.value = true;
  await nextTick();
  assert.deepEqual(calls, [{ initial: true }]);
  active.value = false;
  await nextTick();
  active.value = true;
  await nextTick();
  assert.deepEqual(calls, [{ initial: true }, { initial: false }]);

  scope.stop();
  active.value = false;
  await nextTick();
  active.value = true;
  await nextTick();
  assert.equal(calls.length, 2);
});

test("active refresh coalesces rapid requests into one trailing refresh", async () => {
  const firstRefresh = deferred();
  const calls = [];
  const controller = createActiveRefreshController(
    () => true,
    async (context) => {
      calls.push(context);
      if (calls.length === 1) await firstRefresh.promise;
    },
  );

  const firstRequest = controller.request();
  const secondRequest = controller.request();
  controller.request();
  assert.equal(firstRequest, secondRequest);
  assert.equal(calls.length, 1);

  firstRefresh.resolve();
  await firstRequest;
  assert.deepEqual(calls, [{ initial: true }, { initial: false }]);
});

test("active refresh can run again after a failed request", async () => {
  let attempts = 0;
  const controller = createActiveRefreshController(
    () => true,
    async () => {
      attempts += 1;
      if (attempts === 1) throw new Error("temporary failure");
      return "fresh";
    },
  );

  await assert.rejects(controller.request(), /temporary failure/);
  assert.equal(await controller.request(), "fresh");
  assert.equal(attempts, 2);
});

test("stopped active refresh ignores later requests", async () => {
  let calls = 0;
  const controller = createActiveRefreshController(
    () => true,
    async () => { calls += 1; },
  );

  controller.stop();
  assert.equal(await controller.request(), false);
  assert.equal(calls, 0);
});
