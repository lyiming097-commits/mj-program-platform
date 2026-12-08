import assert from "node:assert/strict";
import test from "node:test";
import { isPendingPoolTask, isPlaceablePoolItem, pendingPoolItems, poolReferenceSupported } from "./taskPoolAcceptance.js";

test("pending pool follows the recipient and current version, even when already positioned or self-created", () => {
  const recipient = { kind: "person", id: "me" };
  const task = { id: "1", isTask: true, workflowStage: "processing", acceptanceState: "pending_acceptance", assigneeUserId: "me", createdByUserId: "me", version: 2 };
  const rows = [{ task, scheduledCount: 4 }, { task: { ...task, version: 1, acceptanceState: "accepted" }, scheduledCount: 0 },
    { task: { ...task, id: "2", assigneeUserId: "other" } }, { task: { ...task, id: "3", acceptanceState: "accepted" } }];
  assert.deepEqual(pendingPoolItems(rows, recipient).map(item => item.task.id), ["1"]);
  assert.equal(isPendingPoolTask({ ...task, assigneeDepartmentId: "7" }, recipient), false);
  assert.equal(isPendingPoolTask({ ...task, assigneeDepartmentId: "7" }, { kind: "department", id: "7" }), true);
  assert.equal(isPendingPoolTask({ ...task, acceptanceSupported: false }), false);
  for (const workflowStage of ["completed", "terminated", "pending_confirmation"]) {
    assert.equal(isPendingPoolTask({ ...task, workflowStage }), false);
  }
  assert.equal(isPendingPoolTask({ ...task, recordOrigin: "external" }), false);
  assert.equal(isPendingPoolTask({ ...task, isTask: false }), false);
  assert.equal(isPlaceablePoolItem({ task, placementAction: "reference", scheduledCount: 4 }, recipient), true,
    "a local pending task remains placeable after one or several references already exist");
});

test("local drag needs the independent-acceptance service while external reference keeps its protocol", () => {
  const local = { placementAction: "reference", task: { recordOrigin: "local" } };
  const external = { placementAction: "reference", task: { recordOrigin: "external" } };
  assert.equal(poolReferenceSupported({ acceptanceSupported: true }, local), false);
  assert.equal(poolReferenceSupported({ independentAcceptanceSupported: true }, local), true);
  assert.equal(poolReferenceSupported({ acceptanceSupported: true }, external), true);
  assert.equal(poolReferenceSupported({}, external), false);
});

test("external pool rows remain reference placements without local acceptance", () => {
  const recipient = { kind: "person", id: "me" };
  const item = { placementAction: "reference", task: { id: "external", isTask: true,
    recordOrigin: "external", acceptanceSupported: false, assigneeUserId: "me", workflowStage: "processing" } };
  assert.equal(isPlaceablePoolItem(item, recipient), true);
  assert.equal(isPendingPoolTask(item.task, recipient), false);
  assert.equal(isPlaceablePoolItem({ ...item, scheduledCount: 1 }, recipient), false);
  assert.equal(isPlaceablePoolItem(item, { kind: "person", id: "other" }), false);
  assert.equal(pendingPoolItems([item, item], recipient).length, 1);
  assert.equal(isPlaceablePoolItem({ ...item, task: { ...item.task, workflowStage: "completed" } }, recipient), false);
});
