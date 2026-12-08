import assert from "node:assert/strict";
import test from "node:test";
import { taskAdministratorMode, setTaskAdministratorMode, taskAdministratorModeGeneration,
  createTaskAdministratorContext, bindTaskAdministratorScope, stampTaskAdministratorResponse,
  taskPermissionsMatchMode } from "./taskAdministratorMode.js";
import { taskAllowedProcessActions } from "./taskWorkflow.js";
import { canTransferTaskFromCard } from "./taskNodePresentation.js";

test("mode starts off and stale permissions cannot cross either mode transition", () => {
  assert.equal(taskAdministratorMode.value, false);
  const task = { isTask: true, workflowStage: "processing", workflowState: "processing", canTransferTask: true,
    taskAdministratorMode: false, availableProcessActions: ["progress", "completed"] };
  const adminTask = { ...task, taskAdministratorMode: true, availableProcessActions: ["completed_directly"] };
  assert.deepEqual(taskAllowedProcessActions(task), ["progress", "completed"]);
  assert.deepEqual(taskAllowedProcessActions(adminTask), []);
  assert.equal(canTransferTaskFromCard(adminTask), false);
  const before = taskAdministratorModeGeneration();
  try {
    setTaskAdministratorMode(true);
    assert.ok(taskAdministratorModeGeneration() > before);
    assert.deepEqual(taskAllowedProcessActions(task), []);
    assert.equal(canTransferTaskFromCard(task), false);
    assert.deepEqual(taskAllowedProcessActions(adminTask), ["completed_directly"]);
    assert.equal(canTransferTaskFromCard(adminTask), true);
    assert.deepEqual(taskAllowedProcessActions({ ...task, taskAdministratorMode: undefined }), []);
  } finally { setTaskAdministratorMode(false); }
  assert.deepEqual(taskAllowedProcessActions(adminTask), []);
  assert.equal(canTransferTaskFromCard(adminTask), false);
  assert.deepEqual(taskAllowedProcessActions(task), ["progress", "completed"]);
});

test("view identities isolate permissions, reject late generations and never inherit another pane's admin actions", () => {
  const left = createTaskAdministratorContext(), right = createTaskAdministratorContext();
  const task = { isTask: true, workflowStage: "processing", workflowState: "processing", canTransferTask: true,
    taskAdministratorMode: true, availableProcessActions: ["completed_directly"] };
  try {
    left.set(true);
    const received = stampTaskAdministratorResponse({ item: { ...task } }, left, left.generation()).item;
    assert.equal(taskPermissionsMatchMode(received), true);
    const other = bindTaskAdministratorScope(received, right);
    assert.equal(right.enabled.value, false);
    assert.deepEqual(taskAllowedProcessActions(other), []);
    assert.equal(canTransferTaskFromCard(other), false);
    left.set(false);
    assert.deepEqual(taskAllowedProcessActions(received), []);
    left.set(true);
    assert.deepEqual(taskAllowedProcessActions(received), [], "returning to admin mode cannot restore old permissions");
    const fresh = stampTaskAdministratorResponse({ ...task }, left, left.generation());
    assert.deepEqual(taskAllowedProcessActions(fresh), ["completed_directly"]);
    left.dispose();
    assert.deepEqual(taskAllowedProcessActions(fresh), [], "unmounted views fail closed");
    assert.equal(right.enabled.value, false);
  } finally { left.dispose(); right.dispose(); }
});
