import assert from "node:assert/strict";
import test from "node:test";
import { createTreeCommand, projectTreeOperations, retryableTreeError, treePreviewRoots } from "./taskTreeOperations.js";
import { createTaskSaveQueue } from "./taskSaveQueue.js";

const tick = () => new Promise((resolve) => setImmediate(resolve));
const networkError = () => new TypeError("Failed to fetch");

test("lost response retries the identical operation, and read failures never resubmit a committed copy", async () => {
  const writes = [], persisted = new Set();
  const command = createTreeCommand(async (body) => {
    writes.push(body); persisted.add(body.operationId);
    if (writes.length === 1) throw networkError();
    return { ok: true, replayed: true };
  }, "operation-1");
  await assert.rejects(command.request("copy", { id: 1, version: 2 }));
  await command.request("copy", { id: 1, version: 900 });
  await command.resume();
  assert.deepEqual(writes[0], writes[1]);
  assert.equal(writes.length, 2);
  assert.equal(persisted.size, 1);
});

test("only opted-in operations retry three times, then stop the whole queue", async () => {
  const calls = [], delays = [], events = [];
  const queue = createTaskSaveQueue({ retryDelay: async (attempt) => delays.push(attempt) });
  queue.subscribe((state) => events.push(state));
  queue.enqueueOperation({ kind: "structure", maxRetries: 3, shouldRetry: retryableTreeError,
    run: async () => { calls.push("move"); throw networkError(); } });
  queue.enqueueOperation({ run: async () => calls.push("later") });
  assert.equal(await queue.whenIdle(), false);
  assert.deepEqual(calls, ["move", "move", "move", "move"]);
  assert.deepEqual(delays, [1, 2, 3]);
  assert.equal(queue.state().pendingCount, 2);
  assert.equal(queue.state().structurePendingCount, 1);
  assert.ok(events.some((event) => event.retryAttempt === 3));
});

test("permission/conflict and programming errors never automatically retry", async () => {
  for (const reason of [Object.assign(new Error("禁止"), { status: 403 }),
    Object.assign(new Error("冲突"), { status: 409 }), new TypeError("Cannot read properties of undefined")]) {
    let calls = 0;
    const queue = createTaskSaveQueue({ retryDelay: async () => assert.fail("must not wait") });
    queue.enqueueOperation({ maxRetries: 3, shouldRetry: retryableTreeError,
      run: async () => { calls++; throw reason; } });
    assert.equal(await queue.whenIdle(), false);
    assert.equal(calls, 1);
  }
});

test("reset during retry delay prevents old-identity writes", async () => {
  let release, calls = 0;
  const queue = createTaskSaveQueue({ retryDelay: () => new Promise((resolve) => { release = resolve; }) });
  queue.enqueueOperation({ maxRetries: 3, shouldRetry: retryableTreeError,
    run: async () => { calls++; throw networkError(); } });
  await tick(); queue.reset(); release(); await tick();
  assert.equal(calls, 1);
  assert.equal(queue.state().pendingCount, 0);
});

test("preview preserves whole branches, removes nested selections once, and never edits canonical tree", () => {
  const tree = { id: "root", children: [{ id: "a", children: [{ id: "child" }] }, { id: "b", children: [] }] };
  const before = structuredClone(tree);
  const roots = treePreviewRoots(tree, ["a", "child"]);
  assert.equal(roots.length, 1);
  const result = projectTreeOperations(tree, [{ id: "op", targetId: "b", roots, mode: "move", placement: "inside" }]);
  assert.deepEqual(tree, before);
  assert.equal(result.children.length, 1);
  const pending = result.children[0].children[0];
  assert.equal(pending.optimisticPending, true);
  assert.equal(pending.children.length, 1);
  assert.equal(pending.children[0].quickCreatePending, true);
});

test("independent copy previews only inherit title, body and branch structure", () => {
  const task = (id, workflowStage, children = []) => ({ id, taskId: id, entityId: id, kind: "task",
    title: `标题${id}`, content: `标题${id}`, detailHtml: `<p>正文${id}</p>`, detailText: `正文${id}`, workflowStage,
    workflowState: workflowStage, acceptanceState: "accepted", acceptedAt: "2026-11-01T08:00:00Z",
    assigneeDepartmentId: "17", assigneeDepartmentName: "研发", assigneeUserId: "other",
    assigneeUserName: "其他人", assignees: [{ userId: "other" }], owner: "研发", person: "研发",
    ownerType: "department", startDate: "2026-11-01", estimatedCompletionDate: "2026-11-09",
    endedAt: "2026-11-08T08:00:00Z", completedAt: "2026-11-08T08:00:00Z",
    participantUserIds: ["participant"], participants: [{ userId: "participant" }],
    taskLabels: ["紧急"], planningHorizon: "long", completionRequiresConfirmation: true,
    processReadState: { eligible: true, unreadCount: 9 }, task: { id, workflowStage },
    isOriginal: false, isReference: true, sourceScope: "department", sourceDepartmentId: "17",
    external: { appId: "external" }, arbitraryFutureTaskMetadata: "must not inherit", children });
  const tree = { id: "root", children: [task("parent", "processing", [
    task("done", "completed"), { id: "text", kind: "category", title: "标签", children: [task("stopped", "terminated")] },
  ]), { id: "target", children: [] }] };
  const before = structuredClone(tree);
  const result = projectTreeOperations(tree, [{ id: "copy", targetId: "target",
    roots: treePreviewRoots(tree, ["parent"]), mode: "copy", copyBehavior: "independent", placement: "inside" }]);
  const pasted = result.children[1].children[0];
  for (const [copy, original] of [[pasted, tree.children[0]], [pasted.children[0], tree.children[0].children[0]],
    [pasted.children[1].children[0], tree.children[0].children[1].children[0]]]) {
    assert.equal(copy.title, original.title);
    assert.equal(copy.content, original.content);
    assert.equal(copy.detailHtml, original.detailHtml);
    assert.equal(copy.detailText, original.detailText);
    assert.equal(copy.workflowStage, "processing");
    assert.equal(copy.workflowState, "unassigned");
    assert.equal(copy.acceptanceState, "unassigned");
    assert.equal(copy.scheduleState, "not_started");
    assert.equal(copy.owner, "待分配");
    for (const key of ["startDate", "estimatedCompletionDate", "endedAt", "assigneeUserId", "assigneeDepartmentId", "person"]) assert.equal(copy[key], "", key);
    for (const key of ["taskId", "entityId", "task", "completedAt", "acceptedAt", "processReadState", "sourceScope",
      "sourceDepartmentId", "external", "arbitraryFutureTaskMetadata", "completionRequiresConfirmation"]) assert.equal(copy[key], undefined, key);
    for (const key of ["assignees", "assigneeUserIds", "participants", "participantUserIds", "taskLabels"]) assert.deepEqual(copy[key], [], key);
    assert.equal(copy.planningHorizon, "short");
    assert.equal(copy.isOriginal, true);
    assert.equal(copy.isReference, false);
    assert.ok(copy.optimisticPending && !copy.canEditTask);
  }
  assert.equal(pasted.children[1].title, "标签");
  assert.equal(pasted.children[1].children.length, 1);
  assert.deepEqual(tree, before);
});

test("reference copies and moves preserve the shared task's assignment, dates and stage", () => {
  const source = { id: "source", kind: "task", taskId: "business-task", acceptanceState: "accepted",
    workflowState: "completed", workflowStage: "completed", startDate: "2026-11-01",
    estimatedCompletionDate: "2026-11-09", endedAt: "2026-11-08T08:00:00Z",
    assigneeDepartmentId: "17", taskLabels: ["保留"], children: [] };
  const tree = { id: "root", children: [source, { id: "target", children: [] }] };
  for (const operation of [{ mode: "copy", copyBehavior: "reference" }, { mode: "move" },
    { mode: "move", preserveIdentity: true }]) {
    const result = projectTreeOperations(tree, [{ id: "op", targetId: "target", roots: [source],
      placement: "inside", ...operation }]);
    const projected = result.children.find(node => node.id === "target").children[0];
    for (const key of ["taskId", "acceptanceState", "workflowState", "workflowStage", "startDate", "estimatedCompletionDate",
      "endedAt", "assigneeDepartmentId", "taskLabels"]) assert.deepEqual(projected[key], source[key], key);
  }
});
