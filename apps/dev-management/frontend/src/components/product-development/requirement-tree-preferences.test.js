import assert from "node:assert/strict";
import test from "node:test";
import { createRequirementTreePreferenceStore } from "./requirement-tree-preferences.js";

const initial = () => ({ revision: "1", requirementTreeSettings: {
  hardware: { pruneAfterFilter: true, expandAfterFilter: true, selectDefaultStages: false }, software: { pruneAfterFilter: true, expandAfterFilter: true, selectDefaultStages: false },
} });
const defer = () => { let resolve; const promise = new Promise((done) => { resolve = done; }); return { promise, resolve }; };
const tick = () => new Promise((resolve) => setImmediate(resolve));

test("user preference reads coalesce and writes persist both pages separately", async () => {
  let server = initial();
  let reads = 0;
  const writes = [];
  const store = createRequirementTreePreferenceStore({ get: async () => { reads += 1; return structuredClone(server); },
    update: async (values) => { writes.push(values); server.requirementTreeSettings[values.kind] = values.settings; server.revision = String(Number(server.revision) + 1); return structuredClone(server); } });
  await Promise.all([store.load(), store.load()]);
  assert.equal(reads, 1);
  await store.update("hardware", { pruneAfterFilter: false, expandAfterFilter: true, selectDefaultStages: true });
  await store.update("software", { pruneAfterFilter: true, expandAfterFilter: false });
  assert.equal(writes[1].revision, "2");
  store.reset();
  await store.load();
  assert.deepEqual(store.state.settings, server.requirementTreeSettings);
  assert.equal(store.state.settings.hardware.selectDefaultStages, true);
  assert.equal(store.state.settings.software.selectDefaultStages, false);
});

test("rapid toggles preserve the newest optimistic selection while serializing requests", async () => {
  const server = initial();
  const held = defer();
  let writes = 0;
  const store = createRequirementTreePreferenceStore({ get: async () => structuredClone(server), update: async ({ kind, settings }) => {
    if (++writes === 1) await held.promise;
    server.requirementTreeSettings[kind] = settings;
    server.revision = String(Number(server.revision) + 1);
    return structuredClone(server);
  } });
  await store.load();
  const first = store.update("hardware", { pruneAfterFilter: false, expandAfterFilter: true });
  await tick();
  store.update("hardware", { pruneAfterFilter: false, expandAfterFilter: false });
  held.resolve();
  await first;
  assert.equal(writes, 2);
  assert.deepEqual(store.state.settings.hardware, { pruneAfterFilter: false, expandAfterFilter: false, selectDefaultStages: false });
  assert.deepEqual(server.requirementTreeSettings.hardware, store.state.settings.hardware);
});

test("failed saves retain the choice for retry and conflicts preserve other user preferences", async () => {
  const server = initial();
  let fail = true;
  const store = createRequirementTreePreferenceStore({ get: async () => structuredClone(server), update: async ({ revision, kind, settings }) => {
    if (fail) { fail = false; throw new Error("offline"); }
    if (revision !== server.revision) throw { status: 409 };
    server.requirementTreeSettings[kind] = settings;
    server.revision = String(Number(server.revision) + 1);
    return structuredClone(server);
  } });
  await store.load();
  await store.update("hardware", { pruneAfterFilter: false, expandAfterFilter: false });
  assert.match(store.state.error, /保存失败/);
  assert.equal(store.state.settings.hardware.pruneAfterFilter, false);
  server.revision = "2";
  server.requirementTreeSettings.software.expandAfterFilter = false;
  await store.retry();
  assert.equal(store.state.error, "");
  assert.equal(store.state.settings.hardware.pruneAfterFilter, false);
  assert.equal(store.state.settings.software.expandAfterFilter, false);
});

test("identity reset discards late reads from the previous identity", async () => {
  const held = defer();
  const store = createRequirementTreePreferenceStore({ get: () => held.promise, update: async () => { throw new Error("must not write"); } });
  const pending = store.load();
  store.reset();
  const old = initial();
  old.requirementTreeSettings.hardware.pruneAfterFilter = false;
  held.resolve(old);
  await pending;
  assert.equal(store.state.loaded, false);
  assert.equal(store.state.settings.hardware.pruneAfterFilter, true);
});

test("identity reset discards an old write response and cancels the old queued selections", async () => {
  const held = defer();
  const writes = [];
  const store = createRequirementTreePreferenceStore({ get: async () => initial(), update: async (values) => {
    writes.push(values);
    await held.promise;
    const response = initial();
    response.requirementTreeSettings.hardware = values.settings;
    response.revision = "2";
    return response;
  } });
  await store.load();
  const old = store.update("hardware", { pruneAfterFilter: false, expandAfterFilter: false });
  await tick();
  store.update("software", { pruneAfterFilter: false, expandAfterFilter: false });
  store.reset();
  await store.load();
  held.resolve();
  await old;
  assert.equal(writes.length, 1);
  assert.deepEqual(store.state.settings, initial().requirementTreeSettings);
  assert.equal(store.state.revision, "1");
});
