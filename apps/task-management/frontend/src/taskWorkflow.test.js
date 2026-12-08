import assert from "node:assert/strict";
import test from "node:test";

import {
  TASK_WORKFLOW_STATES,
  TASK_WORKFLOW_STAGES,
  normalizeTaskProcessActions,
  normalizeTaskWorkflowState,
  taskWorkflowActionMeta,
  taskWorkflowActionColor,
  taskWorkflowActionRequiresDialog,
  taskWorkflowActionsForState,
  taskAcceptanceSupported,
  taskDeadlineWorkflowSupported,
  taskCompletionDateDay,
  taskCompletionDelayDays,
  normalizeTaskAcceptanceState,
  taskScheduleState,
  taskWorkflowDisplayLabel,
  taskWorkflowDisplayState,
  TASK_WORKFLOW_ACTIONS,
  taskAllowedProcessActions,
  isTaskWorkflowTerminal,
} from "./taskWorkflow.js";

const TODAY = "2026-09-18";

test("confirmation display follows the submitted action without changing workflow or permissions", () => {
  for (const [pendingAction, value, label] of [
    ["complete", "completion_confirmation", "完成待确认"],
    ["terminate", "termination_confirmation", "终止待确认"],
  ]) {
    const task = { workflowStage: "pending_confirmation", pendingAction, availableProcessActions: ["withdrawn", "progress"] };
    assert.equal(taskWorkflowDisplayState(task, TODAY), value);
    assert.equal(taskWorkflowDisplayLabel(task, TODAY), label);
    assert.equal(normalizeTaskWorkflowState(task, undefined, TODAY), "pending_confirmation");
    assert.deepEqual(taskAllowedProcessActions(task), ["withdrawn", "progress"]);
    assert.equal(taskWorkflowDisplayState({ ...task, workflowStage: "completed" }, TODAY), "completed");
    assert.equal(taskWorkflowDisplayState({ ...task, leaderIntervention: { pending: { id: "iv" } } }, TODAY), "leader_intervention");
  }
  assert.equal(taskWorkflowDisplayState({ workflow_state: "pending_abort" }, TODAY), "termination_confirmation");
  assert.equal(taskWorkflowDisplayState({ hasPendingAbandonRequest: true }, TODAY), "termination_confirmation");
});

test("workflow surfaces share semantic action colors without changing confirmation dialog tones", () => {
  const grouped = {
    default: ["accepted", "restarted", "abort_rejected", "progress"],
    completion: ["completed", "archived"],
    positive: ["extension_approved", "intervention_continued"],
    transfer: ["transfer"],
    danger: ["abort_requested", "abort_approved", "aborted_by_creator", "extension_rejected", "intervention_abandoned"],
    extension: ["extension_requested", "returned"],
    intervention: ["intervention_requested"],
  };
  for (const [color, actions] of Object.entries(grouped)) {
    for (const action of actions) assert.equal(taskWorkflowActionColor(action), color, action);
  }
  assert.equal(taskWorkflowActionColor(" COMPLETED "), "completion");
  assert.equal(taskWorkflowActionColor(null), "default");
  assert.equal(taskWorkflowActionColor("unknown"), "default");
  assert.equal(taskWorkflowActionMeta("completed").tone, "primary");
  assert.equal(taskWorkflowActionMeta("extension_approved").tone, "primary");
  assert.equal(taskWorkflowActionMeta("abort_rejected").tone, "secondary");
});

test("exposes assignment and acceptance before the time and review workflow states", () => {
  assert.deepEqual(
    TASK_WORKFLOW_STATES.map(({ value, label }) => ({ value, label })),
    [
      { value: "unassigned", label: "未分配" },
      { value: "pending_acceptance", label: "待接收" },
      { value: "not_started", label: "待开始" },
      { value: "processing", label: "进行中" },
      { value: "pending_confirmation", label: "待确认" },
      { value: "leader_intervention", label: "领导介入" },
      { value: "completed", label: "已完成" },
      { value: "terminated", label: "已终止" },
    ],
  );
});

test("leader intervention is a pending overlay and preserves the stored business stage", () => {
  assert.ok(!TASK_WORKFLOW_STAGES.some(stage => stage.value === "leader_intervention"));
  const pending = { id: "iv-1", taskId: "task-1", status: "pending" };
  for (const workflowStage of ["processing", "pending_confirmation"]) {
    for (const startDate of ["", "2000-01-01", "2999-01-01"]) {
      const item = { id: "task-1", workflowStage, acceptanceState: "accepted", startDate,
        leaderIntervention: { supported: true, pending } };
      assert.equal(normalizeTaskWorkflowState(item, undefined, TODAY), "leader_intervention");
      assert.equal(item.workflowStage, workflowStage);
      const restored = normalizeTaskWorkflowState({ ...item, workflowState: "leader_intervention",
        leaderIntervention: { supported: true, pending: null } }, undefined, TODAY);
      assert.equal(restored, workflowStage === "pending_confirmation" ? workflowStage
        : startDate === "2000-01-01" ? "processing" : "not_started");
    }
  }
  assert.equal(normalizeTaskWorkflowState({ id: "task-1", workflow_stage: "processing",
    leader_intervention: { pending: { id: "legacy" } } }), "leader_intervention");
  assert.equal(normalizeTaskWorkflowState({ workflowStage: "processing", workflowState: "leader_intervention" }), "leader_intervention",
    "summary APIs may omit the pending request metadata");
  assert.equal(taskWorkflowDisplayLabel({ leaderIntervention: { pending } }), "领导介入");
  assert.deepEqual(taskWorkflowActionsForState("leader_intervention"), ["progress"],
    "a display state cannot grant leader decision rights");
  for (const workflowStage of ["completed", "terminated"]) {
    assert.equal(normalizeTaskWorkflowState({ workflowStage, leaderIntervention: { pending } }), workflowStage);
  }
  for (const request of [null, {}, [], { id: "iv-1", status: "continued" }, { id: "iv-1", status: "abandoned" },
    { id: "iv-1", taskId: "other", status: "pending" }]) {
    assert.equal(normalizeTaskWorkflowState({ id: "task-1", workflowStage: "processing", workflowState: "leader_intervention",
      startDate: "2000-01-01", leaderIntervention: { pending: request } }), "processing");
  }
});

test("acceptance is independent from schedule and preserves confirmation/terminal precedence", () => {
  for (const acceptanceState of ["unassigned", "pending_acceptance", "accepted"]) {
    for (const startDate of ["", "2026-09-19", TODAY, "2026-09-17"]) {
      const item = { acceptanceState, startDate, workflowStage: "processing" };
      const schedule = !startDate || startDate > TODAY ? "not_started" : "processing";
      assert.equal(taskScheduleState(item, TODAY), schedule);
      assert.equal(normalizeTaskWorkflowState(item, undefined, TODAY), acceptanceState === "accepted" ? schedule : acceptanceState);
      assert.equal(taskWorkflowDisplayLabel(item, TODAY), acceptanceState === "unassigned" ? "未分配"
        : acceptanceState === "pending_acceptance" ? "待接收"
          : schedule === "not_started" ? "待开始" : "进行中");
      for (const workflowStage of ["pending_confirmation", "completed", "terminated"]) {
        assert.equal(normalizeTaskWorkflowState({ ...item, workflowStage }, undefined, TODAY), workflowStage);
      }
    }
  }
});

test("legacy, external and archive tasks do not acquire local acceptance obligations", () => {
  for (const item of [{}, { acceptanceState: "accepted", acceptanceSupported: false },
    { recordOrigin: "external", acceptanceState: "pending_acceptance" },
    { archiveSnapshot: true, acceptanceState: "pending_acceptance" }]) {
    assert.equal(taskAcceptanceSupported(item), false);
    assert.equal(normalizeTaskAcceptanceState(item), "accepted");
  }
  assert.equal(taskAcceptanceSupported({ acceptance_state: "pending_acceptance" }), true);
  assert.equal(normalizeTaskAcceptanceState({ acceptance_state: "pending_acceptance" }), "pending_acceptance");
  assert.equal(normalizeTaskWorkflowState({ recordOrigin: "external", workflowState: "processing", startDate: "" }), "processing");
});

test("unaccepted tasks expose acceptance and cannot complete directly", () => {
  assert.deepEqual(normalizeTaskProcessActions(["accepted", "ACCEPTED", "unknown"]), ["accepted"]);
  assert.equal(taskWorkflowActionRequiresDialog("accepted", {}), true);
  assert.ok(taskWorkflowActionsForState("pending_acceptance").includes("accepted"));
  for (const state of ["unassigned", "pending_acceptance"]) {
    assert.ok(!taskWorkflowActionsForState(state).includes("completed"));
  }
});

test("deadline workflow requires explicit local task capability", () => {
  for (const item of [{}, { deadlineWorkflowSupported: false }, { deadlineWorkflowSupported: "true" },
    { deadlineWorkflowSupported: true, recordOrigin: "external" },
    { deadlineWorkflowSupported: true, external: {} },
    { deadlineWorkflowSupported: true, archiveSnapshot: true }]) {
    assert.equal(taskDeadlineWorkflowSupported(item), false);
  }
  assert.equal(taskDeadlineWorkflowSupported({ deadlineWorkflowSupported: true }), true);
});

test("extension and intervention actions preserve dialog and required explanation contracts", () => {
  const actions = ["extension_requested", "extension_approved", "extension_rejected",
    "intervention_requested", "intervention_continued", "intervention_abandoned"];
  assert.deepEqual(normalizeTaskProcessActions([...actions, "INTERVENTION_REQUESTED", "unknown"]), actions);
  for (const action of actions) {
    assert.equal(taskWorkflowActionRequiresDialog(action, {}), true, action);
    assert.equal(taskWorkflowActionMeta(action).contentRequired === true,
      action === "extension_rejected" || action.startsWith("intervention_"), action);
  }
});

test("completion dates validate real calendar dates without accepting timestamps", () => {
  for (const date of [undefined, null, "", "2026-02-30", "2026-02-29", "2026-11-00", "2026-13-01",
    "2026-11-31", "2026-1-01", "0000-01-01", "2026-11-24T00:00:00Z", "not-a-date"]) {
    assert.equal(taskCompletionDateDay(date), null, String(date));
  }
  assert.equal(taskCompletionDateDay("2024-03-01") - taskCompletionDateDay("2024-02-29"), 1);
  assert.equal(taskCompletionDateDay("2027-01-01") - taskCompletionDateDay("2026-12-31"), 1);
  assert.notEqual(taskCompletionDateDay("0099-01-01"), null, "four-digit early years are not remapped to 1999");
});

test("completion delay is positive only beyond a valid required completion date", () => {
  assert.equal(taskCompletionDelayDays("2026-11-24", "2026-11-24"), 0);
  assert.equal(taskCompletionDelayDays("2026-11-23", "2026-11-24"), 0);
  assert.equal(taskCompletionDelayDays("2026-11-30", "2026-11-24"), 6);
  assert.equal(taskCompletionDelayDays("2027-01-02", "2026-12-31"), 2);
  assert.equal(taskCompletionDelayDays("2024-03-01", "2024-02-28"), 2);
  assert.equal(taskCompletionDelayDays("2026-11-24", ""), null);
  assert.equal(taskCompletionDelayDays("", "2026-11-24"), null);
  assert.equal(taskCompletionDelayDays("2026-02-30", "2026-02-01"), null);
});

test("derives not started and processing from the start date", () => {
  assert.equal(normalizeTaskWorkflowState({
    workflowStage: "processing",
    startDate: "2026-09-19",
  }, undefined, TODAY), "not_started");
  assert.equal(normalizeTaskWorkflowState({
    workflowStage: "processing",
    startDate: TODAY,
  }, undefined, TODAY), "processing");
  assert.equal(normalizeTaskWorkflowState({
    workflow_stage: "processing",
    start_date: "2026-09-17",
  }, undefined, TODAY), "processing");
  assert.equal(normalizeTaskWorkflowState({
    workflowStage: "processing",
    startDate: "invalid",
  }, undefined, TODAY), "not_started");
  for (const startDate of [undefined, null, ""]) {
    assert.equal(normalizeTaskWorkflowState({ workflowStage: "processing", workflowState: "processing", startDate },
      undefined, TODAY), "not_started", "missing dates override an old API's derived processing state");
  }
});

test("missing dates do not reset review, terminal stages or saved archive snapshots", () => {
  for (const workflowStage of ["pending_confirmation", "completed", "terminated"]) {
    assert.equal(normalizeTaskWorkflowState({ workflowStage, startDate: "" }, undefined, TODAY), workflowStage);
  }
  assert.equal(normalizeTaskWorkflowState({ archiveSnapshot: true, workflowState: "processing", startDate: "" },
    undefined, TODAY), "processing");
});

test("folds both legacy confirmation states into one display stage", () => {
  assert.equal(normalizeTaskWorkflowState({
    workflowStage: "completion_pending",
  }, undefined, TODAY), "pending_confirmation");
  assert.equal(normalizeTaskWorkflowState({
    workflowStage: "processing",
    workflowState: "pending_abandon",
  }, undefined, TODAY), "pending_confirmation");
  assert.equal(normalizeTaskWorkflowState({
    workflowStage: "processing",
    has_pending_abandon_request: true,
  }, undefined, TODAY), "pending_confirmation");
  for (const pendingAction of ["complete", "terminate"]) {
    assert.equal(normalizeTaskWorkflowState({
      workflowStage: "processing",
      pendingAction,
    }, undefined, TODAY), "pending_confirmation");
  }
});

test("terminal states take precedence over a future start date", () => {
  for (const workflowState of ["completed", "terminated"]) {
    assert.equal(normalizeTaskWorkflowState({
      workflowStage: workflowState,
      workflowState,
      startDate: "2026-12-31",
    }, undefined, TODAY), workflowState);
  }
});

test("terminal states take precedence over stale confirmation markers", () => {
  for (const workflowStage of ["completed", "terminated"]) {
    assert.equal(normalizeTaskWorkflowState({
      workflowStage,
      pendingAction: "terminate",
      hasPendingAbandonRequest: true,
    }, undefined, TODAY), workflowStage);
  }
});

test("derives the retired initial stage during a rolling deployment", () => {
  const legacyTask = {
    workflowStage: "pending_confirmation",
    availableProcessActions: ["accepted"],
  };
  assert.equal(normalizeTaskWorkflowState({
    ...legacyTask,
    startDate: "2026-09-19",
  }, undefined, TODAY), "not_started");
  assert.equal(normalizeTaskWorkflowState({
    ...legacyTask,
    startDate: TODAY,
  }, undefined, TODAY), "processing");
});

test("completed and terminated tasks expose the restart action", () => {
  for (const state of ["completed", "terminated"]) {
    assert.deepEqual(taskWorkflowActionsForState(state), ["restarted"]);
  }

  assert.deepEqual(taskWorkflowActionMeta("restarted"), {
    label: "重启任务",
    fieldLabel: "重启说明",
    submitLabel: "重启任务",
    successLabel: "任务已重启",
    tone: "primary",
    buttonTone: "warning",
  });
});

test("restart survives process action normalization", () => {
  assert.deepEqual(
    normalizeTaskProcessActions(["restarted", "RESTARTED", "unknown"]),
    ["restarted"],
  );
});

test("unassigned tasks reject stale intervention permissions without removing other authorized actions", () => {
  const actions = ["progress", "completed_directly", "aborted_by_creator", "intervention_requested"];
  const allowed = actions.filter(action => action !== "intervention_requested");
  for (const assignment of [{ acceptanceState: "unassigned" }, { acceptance_state: "unassigned" },
    { workflowState: "unassigned" }, { workflow_state: "unassigned" }]) {
    const task = { workflowStage: "processing", canTransferTask: true, ...assignment };
    assert.deepEqual(taskAllowedProcessActions({ ...task, availableProcessActions: actions }), allowed);
    assert.deepEqual(taskAllowedProcessActions({ ...task, available_process_actions: actions }), allowed);
    assert.deepEqual(taskAllowedProcessActions({ ...task, availableProcessActions: ["intervention_requested"] }), []);
  }
  for (const acceptanceState of ["pending_acceptance", "accepted"]) {
    assert.deepEqual(taskAllowedProcessActions({ acceptanceState, availableProcessActions: actions }), actions);
  }
});

test("terminal tasks reject stale active workflow permissions while preserving authorized registration and restart", () => {
  const actions = Object.keys(TASK_WORKFLOW_ACTIONS);
  for (const workflowStage of ["completed", "terminated"]) {
    for (const workflowState of [workflowStage, "processing", "pending_confirmation"]) {
      const task = { workflowStage, workflowState, availableProcessActions: actions };
      assert.equal(isTaskWorkflowTerminal(task), true);
      assert.deepEqual(taskAllowedProcessActions(task), ["progress", "restarted", "task_archived"]);
      assert.deepEqual(taskAllowedProcessActions({ ...task, availableProcessActions: ["extension_requested"] }), []);
      assert.deepEqual(taskAllowedProcessActions({ ...task, availableProcessActions: ["progress"] }), ["progress"]);
    }
  }
  for (const workflow_state of ["completed", "terminated", "done", "archived", "aborted"]) {
    assert.equal(isTaskWorkflowTerminal({ workflow_state }), true);
    assert.deepEqual(taskAllowedProcessActions({ workflow_state, available_process_actions: ["RESTARTED", "completed", "restarted"] }), ["restarted"]);
  }
  assert.deepEqual(taskAllowedProcessActions({ workflowStage: "processing", availableProcessActions: actions }),
    actions.filter(action => !["task_archived", "task_unarchived"].includes(action)));
  assert.deepEqual(taskAllowedProcessActions({ workflowStage: "completed" }), []);
  assert.deepEqual(taskAllowedProcessActions(null), []);
});

test("only completion that will enter review opens a dialog among stage transitions", () => {
  assert.equal(taskWorkflowActionRequiresDialog("completed", {
    completionRequiresReview: true,
  }), true);
  assert.equal(taskWorkflowActionRequiresDialog("completed", {
    completionRequiresReview: false,
  }), false);
  assert.equal(taskWorkflowActionRequiresDialog("progress", {}), true);

  for (const action of [
    "returned",
    "archived",
    "restarted",
    "abort_requested",
    "abort_approved",
    "abort_rejected",
    "aborted_by_creator",
    "withdrawn",
    "extension_withdrawn",
  ]) {
    assert.equal(taskWorkflowActionRequiresDialog(action, {
      completionRequiresReview: true,
    }), false, `${action} should submit directly`);
  }
});
