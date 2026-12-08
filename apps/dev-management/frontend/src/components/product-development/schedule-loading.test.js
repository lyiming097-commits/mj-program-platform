import assert from "node:assert/strict";
import test from "node:test";
import { createScheduleResource, scheduleDetailSnapshot, scheduleProjectSummary, scheduleResourceState } from "./schedule-loading.js";

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}

function resource(fetch) {
  const state = scheduleResourceState();
  let value = [];
  let active = true;
  const loader = createScheduleResource({ state, fetch, commit: (data) => { value = data; }, isActive: () => active });
  return { state, loader, value: () => value, deactivate: () => { active = false; loader.invalidate(); } };
}

test("schedule columns commit independently and duplicate requests are merged", async () => {
  const delayed = deferred();
  let calls = 0;
  const projects = resource(() => { calls += 1; return delayed.promise; });
  const hardware = resource(() => ["hardware"]);
  const first = projects.loader.load();
  assert.equal(first, projects.loader.load());
  assert.equal(await hardware.loader.load(), true);
  assert.deepEqual(hardware.value(), ["hardware"]);
  assert.equal(projects.state.loading, true);
  delayed.resolve(["project"]);
  assert.equal(await first, true);
  assert.equal(calls, 1);
});

test("background refresh preserves cached data and errors until a successful retry", async () => {
  const delayed = deferred();
  let calls = 0;
  const data = resource(() => ++calls === 1 ? ["cached"] : calls === 2 ? delayed.promise : ["fresh"]);
  await data.loader.load();
  const refresh = data.loader.load();
  assert.equal(data.state.loaded, true);
  assert.deepEqual(data.value(), ["cached"]);
  delayed.reject(new Error("offline"));
  assert.equal(await refresh, false);
  assert.deepEqual(data.value(), ["cached"]);
  assert.equal(data.state.error.message, "offline");
  assert.equal(await data.loader.load(), true);
  assert.deepEqual(data.value(), ["fresh"]);
  assert.equal(data.state.error, null);
});

test("writes and page departure prevent obsolete responses from overwriting data", async () => {
  for (const leave of [false, true]) {
    const delayed = deferred();
    const data = resource(() => delayed.promise);
    const pending = data.loader.load();
    if (leave) data.deactivate();
    else data.loader.invalidate();
    delayed.resolve(["stale"]);
    assert.equal(await pending, false);
    assert.deepEqual(data.value(), []);
    assert.equal(data.state.loading, false);
  }
});

test("a new request after invalidation ignores the old response and old cleanup", async () => {
  const old = deferred();
  const fresh = deferred();
  let calls = 0;
  const data = resource(() => ++calls === 1 ? old.promise : fresh.promise);
  const first = data.loader.load();
  await Promise.resolve();
  data.loader.invalidate();
  const second = data.loader.load();
  old.resolve(["old"]);
  await first;
  assert.equal(data.state.loading, true);
  fresh.resolve(["fresh"]);
  await second;
  assert.deepEqual(data.value(), ["fresh"]);
});

test("project summaries preserve both association sets while detail drafts are isolated", () => {
  const project = { id: 1, name: "project", requirementIds: [2], softwareDefectIds: [3], stages: [{ name: "stage" }], summary: "content", tasks: [] };
  const summary = scheduleProjectSummary(project);
  assert.deepEqual(summary.requirementIds, [2]);
  assert.deepEqual(summary.softwareDefectIds, [3]);
  assert.equal(summary.stages, undefined);
  assert.equal(summary.tasks, undefined);
  assert.equal(summary.summary, undefined);
  const draft = scheduleDetailSnapshot(summary);
  draft.requirementIds.push(4);
  draft.name = "unsaved";
  assert.deepEqual(summary.requirementIds, [2]);
  assert.equal(summary.name, "project");
});
