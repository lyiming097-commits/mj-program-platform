import assert from "node:assert/strict";
import test from "node:test";
import { createTaskSaveQueue } from "./taskSaveQueue.js";
import { taskTimelinePeriods } from "./taskTodoTimelineProjection.js";
import { projectTaskPlanningChange } from "./taskPlanningHorizon.js";

const gate = () => {
  let resolve;
  const promise = new Promise((done) => { resolve = done; });
  return { promise, resolve };
};
const tick = () => new Promise((resolve) => setImmediate(resolve));

test("recovering a committed auto acceptance uses the originating pane context", async () => {
  const navigations = [], apiClient = {}, context = { taskApiClient: apiClient,
    onAutomaticAcceptanceResponse: response => navigations.push(response.automaticAcceptances) };
  const acceptance = [{ taskId: "1", receiptId: "automatic:1:2" }];
  const queue = createTaskSaveQueue({ save: async () => { throw new Error("response lost"); },
    read: async () => { throw new Error("receipt must recover without a detail read"); },
    recover: async (id, operationId, isCurrent, sourceContext) => {
      assert.equal(sourceContext.taskApiClient, apiClient);
      const response = { item: { id, version: 2, assigneeUserId: "me" },
        automaticAcceptances: acceptance, taskMutationReceipt: { taskId: id, operationId, version: 2 } };
      if (isCurrent()) sourceContext.onAutomaticAcceptanceResponse(response);
      return response;
    } });
  queue.enqueue({ task: { id: "1", version: 1, assigneeUserId: "other" },
    payload: { assigneeUserId: "me" }, optimistic: { assigneeUserId: "me" }, getContext: () => context });
  assert.equal(await queue.whenIdle(), false);
  await queue.retry();
  assert.equal(await queue.whenIdle(), true);
  assert.deepEqual(navigations, [acceptance]);
});

test("receipt recovers lost reassignment response and continues unrelated queued edits", async () => {
  const wait = gate(), writes = [], receipts = [];
  const queue = createTaskSaveQueue({ read: async () => { throw new Error("revoked detail must not be read"); },
    save: async (id, payload, context) => {
      writes.push({ id, payload, context });
      if (id === "leaving") { await wait.promise; throw new Error("response lost"); }
      return { item: { id, ...payload, version: 2 } };
    }, recover: async (id, operationId) => {
      receipts.push(operationId);
      return { taskMutationReceipt: { operationId, taskId: id, version: 2 }, item: null,
        unavailableTaskIds: [id], revision: "3", mapVersions: { own: 2 } };
    } });
  const task = { id: "leaving", version: 1, content: "private", canViewDetails: true };
  queue.enqueue({ task, payload: { assigneeUserId: "other" }, optimistic: { assigneeUserId: "other" } });
  queue.enqueue({ task, payload: { content: "late" }, optimistic: { content: "late" } });
  queue.enqueue({ task: { id: "remaining", version: 1 }, payload: { content: "saved" }, optimistic: { content: "saved" } });
  wait.resolve();
  assert.equal(await queue.whenIdle(), false);
  await queue.retry();
  assert.equal(await queue.whenIdle(), true);
  assert.deepEqual(writes.map(row => row.id), ["leaving", "remaining"]);
  assert.deepEqual(receipts, [writes[0].context.operationId]);
  assert.equal(queue.isUnavailable("leaving"), true);
  assert.equal(queue.project(task).content, undefined);
});

test("receipt absence plus inaccessible detail cannot discard an uncommitted task edit", async () => {
  for (const code of ["TASK_MUTATION_NOT_FOUND", "TASK_NOT_FOUND"]) {
    let reads = 0;
    const queue = createTaskSaveQueue({ save: async () => { throw new Error("offline"); },
      recover: async () => { throw Object.assign(new Error("missing"), { code, status: 404 }); },
      read: async () => { reads++; throw Object.assign(new Error("no access"), { code: "TASK_NOT_FOUND", status: 404 }); } });
    queue.enqueue({ task: { id: "1", version: 1 }, payload: { content: "keep" }, optimistic: { content: "keep" } });
    await queue.whenIdle();
    await queue.retry();
    assert.equal(queue.state().pendingCount, 1);
    assert.equal(queue.isUnavailable("1"), false);
    assert.equal(reads, code === "TASK_MUTATION_NOT_FOUND" ? 1 : 0);
  }
});

test("receipt recovery rejects wrong identity and ignores responses from a reset session", async () => {
  const wait = gate();
  let resolveReceipt;
  const queue = createTaskSaveQueue({ save: async () => { throw new Error("lost"); },
    recover: async (id, operationId) => { resolveReceipt = () => ({
      taskMutationReceipt: { taskId: id, operationId }, unavailableTaskIds: [id] }); return wait.promise; } });
  queue.enqueue({ task: { id: "1", version: 1 }, payload: { content: "keep" }, optimistic: { content: "keep" } });
  await queue.whenIdle();
  const retry = queue.retry();
  queue.reset();
  wait.resolve(resolveReceipt());
  await retry;
  assert.equal(queue.isUnavailable("1"), false);
  const invalid = createTaskSaveQueue({ save: async () => { throw new Error("lost"); },
    recover: async () => ({ taskMutationReceipt: { taskId: "2", operationId: "wrong" }, unavailableTaskIds: ["1"] }) });
  invalid.enqueue({ task: { id: "1", version: 1 }, payload: { content: "keep" }, optimistic: { content: "keep" } });
  await invalid.whenIdle();
  await invalid.retry();
  assert.equal(invalid.state().pendingCount, 1);
  assert.equal(invalid.isUnavailable("1"), false);
});

test("uncommitted edit keeps operation identity after a verified safe rebase", async () => {
  const contexts = [];
  const task = { id: "1", content: "old", version: 1 };
  const queue = createTaskSaveQueue({ recover: async () => { throw Object.assign(new Error("missing"), { code: "TASK_MUTATION_NOT_FOUND" }); },
    read: async () => ({ item: { ...task, version: 2, startDate: "2026-01-01" } }),
    save: async (id, payload, context) => { contexts.push(context); if (contexts.length === 1) throw new Error("offline");
      return { item: { ...task, ...payload, version: 3 } }; } });
  queue.enqueue({ task, payload: { content: "new" }, optimistic: { content: "new" } });
  await queue.whenIdle();
  await queue.retry();
  assert.equal(queue.state().pendingCount, 0);
  assert.equal(contexts[0].operationId, contexts[1].operationId);
  assert.deepEqual(contexts.map(row => row.version), [1, 2]);
});

test("older API detail response without receipt keeps normal retry reconciliation", async () => {
  let writes = 0, reads = 0;
  const task = { id: "1", content: "old", version: 1 };
  const queue = createTaskSaveQueue({ recover: async () => ({ item: { ...task, content: "new", version: 2 } }),
    read: async () => { reads++; return { item: { ...task, content: "new", version: 2 } }; },
    save: async () => { writes++; throw new Error("response lost"); } });
  queue.enqueue({ task, payload: { content: "new" }, optimistic: { content: "new" } });
  await queue.whenIdle();
  await queue.retry();
  assert.equal(queue.state().pendingCount, 0);
  assert.equal(writes, 1);
  assert.equal(reads, 1);
});

test("successful reassignment can revoke access without failing or replaying queued edits", async () => {
  const wait = gate(), writes = [], events = [];
  const queue = createTaskSaveQueue({ save: async (id, payload) => {
    writes.push({ id, payload });
    if (id === "leaving") { await wait.promise; return { item: null, task: null,
      unavailableTaskIds: [id], revision: "2", mapVersions: { mine: 2 } }; }
    return { item: { id, ...payload, version: 2 } };
  } });
  queue.subscribe(event => events.push(event));
  const task = { id: "leaving", version: 1, content: "private", canViewDetails: true };
  const oldRead = queue.beginRead();
  queue.enqueue({ task, payload: { assigneeUserId: "other" }, optimistic: { assigneeUserId: "other" } });
  queue.enqueue({ task, payload: { content: "late" }, optimistic: { content: "late" } });
  queue.enqueue({ task: { id: "remaining", version: 1 }, payload: { content: "saved" }, optimistic: { content: "saved" } });
  wait.resolve();
  assert.equal(await queue.whenIdle(), true);
  assert.deepEqual(writes.map(write => write.id), ["leaving", "remaining"]);
  assert.equal(queue.state().error, "");
  assert.ok(events.some(event => event.phase === "unavailable" && event.taskId === "leaving" && event.item === null));
  assert.deepEqual(queue.project(task), { id: "leaving", canViewDetails: false, detailsRedacted: true });
  queue.observeMutation({ ...task, version: 2 });
  assert.equal(queue.project(task).content, undefined, "a stale companion pane cannot reinsert the revoked task");
  queue.observeSnapshot([task], oldRead);
  assert.equal(queue.isUnavailable("leaving"), true, "a pre-reassignment read cannot restore access");
  queue.observeSnapshot([{ ...task, version: 3 }], queue.beginRead());
  assert.equal(queue.isUnavailable("leaving"), false, "a fresh authorized snapshot can restore access later");
  queue.reset();
  assert.equal(queue.isUnavailable("leaving"), false);
});

test("reset clears old-session writers and lets the new session save immediately", async () => {
  const writes = [];
  const queue = createTaskSaveQueue({ save: async (id, payload) => {
    writes.push(id); return { item: { id, ...payload, version: 2 } };
  } });
  queue.setExternalBusy('old-session-workflow', true);
  queue.enqueue({ task: { id: 'old', version: 1 }, payload: { content: 'old' }, optimistic: { content: 'old' } });
  const oldWait = queue.whenIdle();
  queue.reset();
  assert.equal(queue.isExternalBusy(), false);
  assert.equal(await oldWait, true);
  queue.enqueue({ task: { id: 'new', version: 1 }, payload: { content: 'new' }, optimistic: { content: 'new' } });
  await tick();
  assert.deepEqual(writes, ['new']);
  assert.equal(await queue.whenIdle(), true);
});

test("a new external writer taking over before drain resumes still blocks queued edits", async () => {
  let writes = 0;
  const queue = createTaskSaveQueue({ save: async (id, payload) => {
    writes++; return { item: { id, ...payload, version: 2 } };
  } });
  queue.setExternalBusy('workflow', true);
  queue.enqueue({ task: { id: 'one', version: 1 }, payload: { content: 'saved' }, optimistic: { content: 'saved' } });
  queue.setExternalBusy('workflow', false);
  queue.setExternalBusy('attachment', true);
  await tick();
  assert.equal(writes, 0);
  queue.setExternalBusy('attachment', false);
  assert.equal(await queue.whenIdle(), true);
  assert.equal(writes, 1);
});

test("queued deadline edits preserve the manual horizon before and after saving", async () => {
  const instant = "2026-11-03T04:00:00Z", serverTime = "2026-11-03T04:00:01Z";
  const task = { id: "auto", version: 1, planningHorizon: "short", planningHorizonAutoApplied: false };
  const wait = gate();
  const writes = [];
  const queue = createTaskSaveQueue({ now: () => instant, save: async (_id, payload) => {
    writes.push(payload);
    await wait.promise;
    Object.assign(task, projectTaskPlanningChange(task, payload, serverTime), { version: task.version + 1 });
    return { item: { ...task } };
  } });
  const enqueue = (payload) => queue.enqueue({ task: queue.project(task), payload, optimistic: payload });
  enqueue({ estimatedCompletionDate: "2026-11-30" });
  assert.equal(queue.project(task).planningHorizon, "short");
  assert.equal(queue.project(task).planningHorizonChangedAt, undefined);
  enqueue({ planningHorizon: "short" });
  enqueue({ estimatedCompletionDate: "2027-01-01" });
  assert.equal(queue.project(task).planningHorizon, "short");
  wait.resolve();
  assert.equal(await queue.whenIdle(), true);
  assert.equal(queue.project(task).planningHorizon, "short");
  assert.equal(queue.project(task).planningHorizonAutoApplied, false);
  assert.equal(queue.project(task).planningHorizonChangedAt, undefined);
  assert.deepEqual(writes, [{ estimatedCompletionDate: "2026-11-30" }, { planningHorizon: "short" },
    { estimatedCompletionDate: "2027-01-01" }]);
});

test("failed deadline edits preserve the horizon and a lost committed response does not double-save", async () => {
  const instant = "2026-11-03T04:00:00Z";
  const task = { id: "auto", version: 1, planningHorizon: "short", planningHorizonAutoApplied: false };
  const failed = createTaskSaveQueue({ now: () => instant, save: async () => { throw new Error("offline"); } });
  failed.enqueue({ task, payload: { estimatedCompletionDate: "2026-11-30" }, optimistic: { estimatedCompletionDate: "2026-11-30" } });
  assert.equal(await failed.whenIdle(), false);
  assert.equal(failed.project(task).planningHorizon, "short");
  failed.discard();
  assert.equal(failed.project(task).planningHorizon, "short");
  let writes = 0;
  const queue = createTaskSaveQueue({ now: () => instant, read: async () => ({ item: task }),
    save: async (_id, payload) => {
      writes++;
      Object.assign(task, projectTaskPlanningChange(task, payload, instant), { version: 2 });
      throw new Error("response lost");
    } });
  const payload = { planningHorizon: "short", estimatedCompletionDate: "2026-11-30" };
  queue.enqueue({ task: { ...task }, payload, optimistic: payload });
  await queue.whenIdle();
  await queue.retry();
  assert.equal(writes, 1);
  assert.equal(queue.state().pendingCount, 0);
  assert.equal(queue.project(task).planningHorizon, "short");
});

test("pending and failed date changes immediately update calendar periods and discard restores the plan", async () => {
  const task = { id: "plan", version: 1, startDate: "2026-10-20", estimatedCompletionDate: "2026-10-23",
    workflowStage: "processing", timelinePeriods: [
      { startDate: "2026-09-01", endDate: "2026-09-02", workflowStage: "completed" },
      { startDate: "2026-10-20", estimatedCompletionDate: "2026-10-23", workflowStage: "processing" },
    ] };
  const queue = createTaskSaveQueue({ save: async () => { throw new Error("offline"); } });
  queue.enqueue({ task, payload: { startDate: "2026-10-24" }, optimistic: { startDate: "2026-10-24" } });
  const plan = () => taskTimelinePeriods(queue.project(task), "2026-10-20").at(-1);
  assert.equal(plan().planStartDate, "2026-10-24");
  assert.equal(plan().planEndDate, "2026-10-24");
  assert.deepEqual(queue.project(task).timelinePeriods[0], task.timelinePeriods[0]);
  await queue.whenIdle();
  assert.equal(plan().estimatedCompletionDate, "");
  queue.discard();
  assert.equal(plan().planStartDate, "2026-10-20");
  assert.equal(plan().planEndDate, "2026-10-23");
});

test("manual labels and deadline edits retain operation metadata without sending client timestamps", async () => {
  const instant = "2026-11-03T17:30:00Z";
  const task = { id: "long", version: 1, planningHorizon: "short", startDate: "2026-11-01",
    estimatedCompletionDate: "", planningHorizonChangedAt: "", estimatedCompletionSetAt: "" };
  const calls = [];
  const queue = createTaskSaveQueue({ now: () => instant, save: async (_id, payload) => {
    calls.push(payload); throw new Error("offline");
  } });
  queue.enqueue({ task, payload: { planningHorizon: "long" }, optimistic: { planningHorizon: "long" } });
  queue.enqueue({ task: queue.project(task), payload: { estimatedCompletionDate: "2026-11-30" },
    optimistic: { estimatedCompletionDate: "2026-11-30" } });
  assert.equal(queue.project(task).planningHorizonChangedAt, instant);
  assert.equal(queue.project(task).estimatedCompletionSetAt, instant);
  await queue.whenIdle();
  assert.deepEqual(calls, [{ planningHorizon: "long" }]);
  queue.discard();
  assert.equal(queue.project(task).planningHorizonChangedAt, "");
  assert.equal(queue.project(task).estimatedCompletionSetAt, "");
});

test("optimistic edits stay ahead of ordered responses, with latest versions across tasks", async () => {
  const requests = [], first = gate(), second = gate();
  const tasks = { a: { id: "a", content: "old", version: 1 }, b: { id: "b", version: 5 } };
  let revision = 10;
  const queue = createTaskSaveQueue({ save: async (id, payload, context) => {
    requests.push({ id, payload, context });
    await (requests.length === 1 ? first.promise : requests.length === 2 ? second.promise : null);
    assert.equal(context.version, tasks[id].version);
    assert.equal(Number(context.revision), revision);
    Object.assign(tasks[id], payload, { version: tasks[id].version + 1 });
    return { item: { ...tasks[id] }, revision: String(++revision), orgRevision: "1" };
  } });
  const enqueue = (id, payload) => queue.enqueue({ task: { ...tasks[id] }, payload,
    optimistic: payload, getContext: () => ({ revision: "10", orgRevision: "1" }) });
  enqueue("a", { content: "first" });
  enqueue("a", { content: "second", estimatedCompletionDate: "2026-10-18" });
  enqueue("b", { content: "other" });
  assert.equal(queue.project(tasks.a).content, "second");
  assert.equal(requests.length, 1);
  first.resolve();
  await tick();
  assert.equal(requests.length, 2);
  assert.equal(queue.project(tasks.a).content, "second", "older save cannot paint over a later edit");
  second.resolve();
  assert.equal(await queue.whenIdle(), true);
  assert.deepEqual(requests.map((row) => row.context.version), [1, 2, 5]);
  assert.equal(queue.project({ id: "a", version: 1, content: "stale read" }).content, "second");
});

test("a newer document revision observed outside the edit queue is retained for the next text save", async () => {
  let mapVersion = 2;
  const contexts = [];
  const task = { id: "text:11111111-1111-4111-8111-111111111111:a", version: 1, content: "原文字" };
  const queue = createTaskSaveQueue({ save: async (id, payload, context) => {
    contexts.push(context);
    mapVersion += 1;
    return { item: { ...task, ...payload, version: context.version + 1 }, mapVersions: { map: mapVersion } };
  } });
  const getContext = () => ({ documentStorageVersion: 1, mapVersions: { map: mapVersion } });
  queue.enqueue({ task, payload: { content: "第一次" }, optimistic: { content: "第一次" }, getContext });
  assert.equal(await queue.whenIdle(), true);
  // A separately confirmed conversion or move has advanced the same map.
  mapVersion += 1;
  queue.enqueue({ task, payload: { content: "第二次" }, optimistic: { content: "第二次" }, getContext });
  assert.equal(await queue.whenIdle(), true);
  assert.equal(contexts[0].mapVersions.map, 2);
  assert.equal(contexts[1].mapVersions.map, 4);
});

test("a stale editor cannot borrow a newer confirmed version from the other pane", async () => {
  const baseline = { id: "a", content: "original", version: 1 };
  const current = { ...baseline, content: "other pane", version: 2 };
  let writes = 0;
  const queue = createTaskSaveQueue({ save: async () => { writes++; }, read: async () => ({ item: current }) });
  queue.observeMutation(current);
  queue.enqueue({ task: current, baseline, payload: { content: "old draft" }, optimistic: { content: "old draft" } });
  assert.equal(await queue.whenIdle(), false);
  assert.equal(writes, 0);
  assert.match(queue.state().error, /同一字段/);
  await queue.retry();
  assert.equal(writes, 0);
  assert.match(queue.state().error, /同一字段/);
  assert.equal(queue.project(current).content, "old draft");
  queue.discard();
  assert.equal(queue.project(current).content, "other pane");
});

test("a refreshed snapshot cannot replace the baseline of an already open editor", async () => {
  const baseline = { id: "a", content: "original", version: 1 };
  const current = { ...baseline, content: "remote edit", version: 2 };
  let writes = 0;
  const queue = createTaskSaveQueue({ save: async () => { writes++; } });
  queue.observeContext({ revision: "5", mapVersions: { map: 8 } });
  queue.enqueue({ task: current, baseline, payload: { content: "old draft" }, optimistic: { content: "old draft" } });
  assert.equal(await queue.whenIdle(), false);
  assert.equal(writes, 0);
  assert.match(queue.state().error, /同一字段/);
});

test("an unchanged draft field can follow a confirmed workflow change", async () => {
  const baseline = { id: "a", content: "original", workflowStage: "processing", version: 1 };
  const current = { ...baseline, workflowStage: "completed", version: 2 };
  const writes = [];
  const queue = createTaskSaveQueue({ save: async (_id, payload, context) => {
    writes.push(context.version);
    return { item: { ...current, ...payload, version: 3 } };
  } });
  queue.observeMutation(current);
  queue.enqueue({ task: current, baseline, payload: { content: "edited" }, optimistic: { content: "edited" } });
  assert.equal(await queue.whenIdle(), true);
  assert.deepEqual(writes, [2]);
  assert.equal(queue.project(baseline).workflowStage, "completed");
});

test("an editor opened on the first pending edit can queue its next title safely", async () => {
  const task = { id: "a", content: "original", version: 1 };
  const wait = gate();
  const writes = [];
  const queue = createTaskSaveQueue({ save: async (_id, payload, context) => {
    writes.push(context.version);
    if (writes.length === 1) await wait.promise;
    return { item: { ...task, ...payload, version: context.version + 1 } };
  } });
  queue.enqueue({ task, baseline: task, payload: { content: "first" }, optimistic: { content: "first" } });
  const nextBaseline = queue.project(task);
  queue.enqueue({ task: nextBaseline, baseline: nextBaseline, payload: { content: "second" }, optimistic: { content: "second" } });
  wait.resolve();
  assert.equal(await queue.whenIdle(), true);
  assert.deepEqual(writes, [1, 2]);
  assert.equal(queue.project(task).content, "second");
});

test("failure pauses following edits, preserves drafts, and explicit retry resumes in order", async () => {
  let fail = true;
  const task = { id: "a", content: "old", version: 1, canEditTask: true };
  const sent = [];
  const queue = createTaskSaveQueue({ read: async () => ({ item: { ...task }, revision: "1" }),
    save: async (id, payload) => {
      sent.push(payload);
      if (fail) throw new Error("offline");
      Object.assign(task, payload, { version: task.version + 1 });
      return { item: { ...task } };
    } });
  queue.enqueue({ task, payload: { content: "first" }, optimistic: { content: "first" } });
  queue.enqueue({ task, payload: { content: "second" }, optimistic: { content: "second" } });
  assert.equal(await queue.whenIdle(), false);
  assert.equal(sent.length, 1);
  assert.equal(queue.project(task).content, "second");
  fail = false;
  await queue.retry();
  assert.equal(task.content, "second");
  assert.deepEqual(sent.map((row) => row.content), ["first", "first", "second"]);
  assert.equal(queue.state().pendingCount, 0);
});

test("a committed write with lost response is reconciled without a duplicate PATCH", async () => {
  const task = { id: "a", estimatedCompletionDate: "", assigneeUserIds: ["me"],
    recipients: [{ type: "employee", id: "me", name: "本人" }], version: 1 };
  let writes = 0;
  const queue = createTaskSaveQueue({ save: async (id, payload) => {
    writes += 1;
    Object.assign(task, payload, { version: 2 });
    task.estimatedCompletionDate = "";
    task.recipients[0].name = "本人";
    throw new Error("response lost");
  }, read: async () => ({ item: task }) });
  const payload = { estimatedCompletionDate: null, assigneeUserIds: ["me"], recipients: [{ type: "employee", id: "me" }] };
  queue.enqueue({ task: { ...task }, payload, optimistic: payload });
  await queue.whenIdle();
  await queue.retry();
  assert.equal(writes, 1);
  assert.equal(queue.state().pendingCount, 0);
});

test("repeated retries never silently overwrite someone else's change to the same field", async () => {
  const original = { id: "a", content: "old", version: 1 };
  const queue = createTaskSaveQueue({ save: async () => { throw new Error("conflict"); },
    read: async () => ({ item: { ...original, content: "someone else", version: 2 } }) });
  queue.enqueue({ task: original, payload: { content: "mine" }, optimistic: { content: "mine" } });
  await queue.whenIdle();
  await queue.retry();
  assert.match(queue.state().error, /其他人修改/);
  await queue.retry();
  assert.match(queue.state().error, /其他人修改/);
  assert.equal(queue.project(original).content, "mine");
  queue.discard();
  assert.equal(queue.project(original).content, "someone else");
});

test("session reset ignores late responses and does not expose another session's edits", async () => {
  const original = { id: "a", content: "old", startDate: "", version: 1 };
  const pending = gate();
  const queue = createTaskSaveQueue({ save: async () => {
    await pending.promise;
    return { item: { ...original, content: "saved", version: 2 } };
  } });
  queue.setExternalBusy("workflow", true);
  queue.enqueue({ task: original, payload: { content: "saved" }, optimistic: { content: "saved" } });
  assert.equal(queue.discard(), false);
  queue.setExternalBusy("workflow", false);
  await tick();
  queue.reset();
  pending.resolve();
  await tick();
  assert.equal(queue.project(original).content, "old");
  assert.equal(queue.state().pendingCount, 0);
});

test("an earlier workflow save finishes before a queued edit uses its new version", async () => {
  const original = { id: "a", content: "old", workflowStage: "processing", version: 1 };
  const writes = [];
  const queue = createTaskSaveQueue({ save: async (id, payload, context) => {
    writes.push(context);
    return { item: { ...original, ...payload, workflowStage: "completed", version: 3 } };
  } });
  queue.setExternalBusy("workflow", true);
  queue.enqueue({ task: original, payload: { content: "new" }, optimistic: { content: "new" } });
  await tick();
  assert.equal(writes.length, 0);
  queue.observeMutation({ ...original, workflowStage: "completed", version: 2 });
  queue.setExternalBusy("workflow", false);
  await queue.whenIdle();
  assert.equal(writes[0].version, 2);
  assert.equal(queue.project(original).workflowStage, "completed");
});

test("confirmed workflow mutations notify both panes without losing an unsent title", async () => {
  const original = { id: "a", content: "old", workflowStage: "processing", version: 1 };
  const queue = createTaskSaveQueue({ save: async (_id, payload, context) => ({
    item: { ...original, ...payload, workflowStage: "completed", version: context.version + 1 },
  }) });
  const left = [], right = [];
  queue.subscribe((event) => { if (event.item) left.push(event.item); });
  queue.subscribe((event) => { if (event.item) right.push(event.item); });
  queue.setExternalBusy("workflow", true);
  queue.enqueue({ task: original, payload: { content: "draft" }, optimistic: { content: "draft" } });
  queue.observeMutation({ ...original, workflowStage: "completed", version: 2 });
  assert.deepEqual(left.at(-1), right.at(-1));
  assert.equal(left.at(-1).workflowStage, "completed");
  assert.equal(left.at(-1).content, "draft");
  queue.setExternalBusy("workflow", false);
  await queue.whenIdle();
  queue.observeMutation({ ...left.at(-1), workflowStage: "processing", version: 4 });
  assert.equal(left.at(-1).workflowStage, "processing");
  assert.deepEqual(left.at(-1), right.at(-1));
});

test("discarding a failed later edit retains the earlier successful edit", async () => {
  const task = { id: "a", content: "old", estimatedCompletionDate: "", version: 1 };
  const first = gate();
  const queue = createTaskSaveQueue({ save: async (id, payload) => {
    if ("estimatedCompletionDate" in payload) throw new Error("invalid date");
    await first.promise;
    return { item: { ...task, ...payload, version: 2 } };
  } });
  queue.enqueue({ task, payload: { content: "saved" }, optimistic: { content: "saved" } });
  queue.enqueue({ task, payload: { estimatedCompletionDate: "2026-10-20" }, optimistic: { estimatedCompletionDate: "2026-10-20" } });
  first.resolve();
  await queue.whenIdle();
  queue.discard();
  assert.equal(queue.project(task).content, "saved");
  assert.equal(queue.project(task).estimatedCompletionDate, "");
});

test("creation commands serialize with edits and retain dependent input through failure and retry", async () => {
  const first = gate(), calls = [];
  let failChild = true, parentId = "";
  const queue = createTaskSaveQueue({ save: async (_id, payload) => {
    calls.push("edit");
    return { item: { id: "old", version: 2, ...payload }, revision: "4" };
  } });
  queue.enqueueOperation({ run: async () => {
    calls.push("parent");
    await first.promise;
    parentId = "101";
    return { revision: "2" };
  } });
  queue.enqueueOperation({ run: async ({ context, retry }) => {
    assert.equal(parentId, "101");
    assert.equal(context.revision, "2");
    calls.push(retry ? "retry-child" : "child");
    if (failChild) throw new Error("child rejected");
    return { revision: "3" };
  } });
  queue.enqueue({ task: { id: "old", version: 1 }, payload: { content: "new" }, optimistic: { content: "new" } });
  assert.deepEqual(calls, ["parent"]);
  first.resolve();
  assert.equal(await queue.whenIdle(), false);
  assert.deepEqual(calls, ["parent", "child"]);
  assert.equal(queue.state().pendingCount, 2);
  failChild = false;
  await queue.retry();
  assert.deepEqual(calls, ["parent", "child", "retry-child", "edit"]);
  assert.equal(queue.state().pendingCount, 0);
});

test("discard cancels unsaved dependent creations without touching successful creations", async () => {
  const calls = [], first = gate();
  const queue = createTaskSaveQueue({});
  queue.enqueueOperation({ run: async () => { await first.promise; calls.push("saved"); }, onDiscard: () => calls.push("discard-saved") });
  queue.enqueueOperation({ run: async () => { throw new Error("rejected"); }, onDiscard: () => calls.push("discard-child") });
  queue.enqueueOperation({ run: async () => calls.push("must-not-run"), onDiscard: () => calls.push("discard-grandchild") });
  first.resolve();
  await queue.whenIdle();
  assert.equal(queue.discard(), true);
  assert.deepEqual(calls, ["saved", "discard-child", "discard-grandchild"]);
});
