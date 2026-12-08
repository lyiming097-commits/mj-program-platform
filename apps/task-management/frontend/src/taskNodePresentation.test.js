import assert from "node:assert/strict";
import test from "node:test";
import { taskCardActions, taskCardPrimaryAction, taskCardPrimaryActions, taskCardDrawerActions, canAcceptTaskFromCard, canRegisterTaskFromCard, canTransferTaskFromCard } from "./taskNodePresentation.js";
import { TASK_WORKFLOW_ACTIONS } from "./taskWorkflow.js";

const task = {
  kind: "task", isTask: true, canEditTask: true, canEdit: true, canViewDetails: true,
  workflowStage: "processing", acceptanceState: "pending_acceptance",
  independentAcceptanceSupported: true, deadlineWorkflowSupported: true,
  availableProcessActions: Object.keys(TASK_WORKFLOW_ACTIONS),
};
test("card actions use compact labels and only server-authorized workflows", () => {
  const actions = taskCardActions(task);
  assert.equal(actions.length, Object.keys(TASK_WORKFLOW_ACTIONS).length - 5);
  assert.ok(actions.every(item => item.action !== "progress"));
  assert.ok(actions.every(item => [2, 4].includes([...item.label].length)));
  assert.equal(actions.find(item => item.action === "intervention_requested").label, "领导介入");
  assert.equal(actions.find(item => item.action === "accepted").label, "接收");
  assert.deepEqual(taskCardActions({ ...task, canEditTask: false, availableProcessActions: ["completed", "unknown"] }),
    [{ action: "completed", label: "完成" }]);
  assert.deepEqual(taskCardActions({ ...task, canEditTask: false, availableProcessActions: [] }), []);
});
test("cards keep extension requests and withdrawals but move both review actions off the map", () => {
  const review = { ...task, canTransferTask: false,
    availableProcessActions: ["extension_approved", "extension_rejected", "progress"] };
  assert.deepEqual(taskCardActions(review), []);
  assert.deepEqual(taskCardPrimaryActions(review), []);
  assert.deepEqual(taskCardDrawerActions(review), []);
  assert.equal(canRegisterTaskFromCard(review), true);
  for (const action of ["extension_requested", "extension_withdrawn"]) {
    assert.deepEqual(taskCardActions({ ...review, availableProcessActions: [action] }).map(item => item.action), [action]);
  }
  assert.deepEqual(review.availableProcessActions, ["extension_approved", "extension_rejected", "progress"],
    "presentation must preserve the server capabilities used by detail approvals");
});
test("role capabilities separate assignment, direct completion, withdrawal and registration", () => {
  const admin = { ...task, canEditTask: false, canEdit: false, canTransferTask: true,
    availableProcessActions: ["completed_directly", "aborted_by_creator", "intervention_requested"] };
  assert.equal(taskCardPrimaryAction(admin), null);
  assert.deepEqual(new Set(taskCardDrawerActions(admin).map(row => row.action)),
    new Set(["transfer", "completed_directly", "aborted_by_creator", "intervention_requested"]));
  assert.equal(canRegisterTaskFromCard(admin), false);
  const waiting = { ...task, canTransferTask: false, workflowStage: "pending_confirmation",
    availableProcessActions: ["withdrawn", "progress"] };
  assert.deepEqual(taskCardActions(waiting), [{ action: "withdrawn", label: "撤回" }]);
  assert.equal(canRegisterTaskFromCard(waiting), true);
  const unassigned = { ...admin, acceptanceState: "unassigned", workflowState: "unassigned" };
  assert.equal(taskCardActions(unassigned).find(row => row.action === "transfer").label, "分配");
  assert.deepEqual(taskCardPrimaryActions(unassigned), [{ action: "transfer", label: "分配" }]);
  assert.deepEqual(new Set(taskCardDrawerActions(unassigned).map(row => row.action)),
    new Set(["completed_directly", "aborted_by_creator"]));
  assert.ok(taskCardActions(unassigned).every(row => row.action !== "intervention_requested"));
  assert.equal(canRegisterTaskFromCard({ ...unassigned, availableProcessActions: [...unassigned.availableProcessActions, "progress"] }), true);
  assert.deepEqual(taskCardPrimaryActions({ ...unassigned, canTransferTask: false }), []);
});
test("suppressed card actions cannot retain transfer or acceptance through independent capability gates", () => {
  const suppressed = { ...task, cardActionsSuppressed: true };
  assert.deepEqual(taskCardActions(suppressed), []);
  assert.equal(canAcceptTaskFromCard(suppressed), false);
  assert.equal(canTransferTaskFromCard(suppressed), false);
});
test("direct completion is primary only for the signed-in assignee and never grants an action", () => {
  const own = { ...task, assigneeUserId: "me", acceptanceState: "accepted", canTransferTask: false,
    availableProcessActions: ["completed_directly", "aborted_by_creator"] };
  assert.deepEqual(taskCardPrimaryActions(own, "me"), [{ action: "completed_directly", label: "完成" }]);
  assert.deepEqual(taskCardDrawerActions(own, "me"), [{ action: "aborted_by_creator", label: "终止" }]);
  for (const viewer of ["", "other"]) {
    assert.deepEqual(taskCardPrimaryActions(own, viewer), []);
    assert.ok(taskCardDrawerActions(own, viewer).some(item => item.action === "completed_directly"));
  }
  assert.deepEqual(taskCardPrimaryActions({ ...own, assigneeDepartmentId: "department" }, "me"), []);
  assert.deepEqual(taskCardPrimaryActions({ ...own, availableProcessActions: [] }, "me"), []);
  assert.deepEqual(taskCardPrimaryActions({ ...own, personalWorkReadOnly: true }, "me"), []);
  assert.equal(taskCardPrimaryAction({ ...own, assigneeUserId: "", assigneeUserIds: ["me"] }, "me")?.action, "completed_directly");
});
test("unassigned cards expose no workflow or transfer actions even when the service lists them", () => {
  const unassigned = { ...task, acceptanceState: "unassigned" };
  assert.deepEqual(taskCardActions(unassigned), []);
  assert.equal(canAcceptTaskFromCard(unassigned), false);
  assert.equal(canTransferTaskFromCard(unassigned), false);
  assert.deepEqual(taskCardActions({ ...unassigned, workflowState: "unassigned" }), []);
  assert.deepEqual(taskCardActions({ ...unassigned, workflowStage: "completed", availableProcessActions: ["restarted"] }),
    [{ action: "restarted", label: "重启" }]);
});
test("registration has its own capability and is available on unassigned and ended tasks", () => {
  for (const patch of [{ acceptanceState: "unassigned" }, { workflowStage: "completed" }, { workflowStage: "terminated" }]) {
    const item = { ...task, ...patch, availableProcessActions: ["progress"] };
    assert.equal(canRegisterTaskFromCard(item), true);
    assert.ok(taskCardActions(item).every(action => action.action !== "progress"));
  }
  assert.equal(canRegisterTaskFromCard({ ...task, availableProcessActions: [] }), false);
});
test("cards preserve capability gates and reject read-only, draft and redacted contexts", () => {
  for (const patch of [{ personalWorkReadOnly: true }, { detailsRedacted: true }, { canViewDetails: false },
    { isDeleted: true }, { quickCreate: true }, { optimisticPending: true }, { isProjectionContext: true },
    { manualArchive: true }, { timelineUnavailable: true }, { kind: "category" }, { isTask: false }]) {
    assert.deepEqual(taskCardActions({ ...task, ...patch }), [], JSON.stringify(patch));
    assert.equal(canRegisterTaskFromCard({ ...task, ...patch }), false, JSON.stringify(patch));
  }
  const legacy = taskCardActions({ ...task, independentAcceptanceSupported: false, deadlineWorkflowSupported: false });
  assert.ok(legacy.every(item => item.action !== "accepted" && !/^(extension|intervention)_/.test(item.action)));
  const ended = taskCardActions({ ...task, workflowStage: "completed", acceptanceState: "accepted", availableProcessActions: ["restarted"] });
  assert.deepEqual(ended, [{ action: "restarted", label: "重启" }]);
});
test("primary card actions distinguish completion and termination confirmation without duplicating the drawer", () => {
  for (const [action, label, patch] of [
    ["accepted", "接收任务", {}],
    ["completed", "完成", { acceptanceState: "accepted" }],
    ["archived", "确认完成", { acceptanceState: "accepted", workflowStage: "pending_confirmation" }],
    ["abort_approved", "确认终止", { acceptanceState: "accepted", workflowStage: "pending_confirmation" }],
  ]) {
    const item = { ...task, ...patch, availableProcessActions: [action, "progress", "extension_requested"] };
    assert.deepEqual(taskCardPrimaryAction(item), { action, label });
    const drawer = taskCardDrawerActions(item);
    assert.ok(drawer.some(item => item.action === "extension_requested"), "secondary workflows stay in the drawer");
    assert.ok(drawer.every(item => item.action !== action && item.action !== "progress"));
    const forbidden = { ...item, availableProcessActions: [] };
    assert.equal(taskCardPrimaryAction(forbidden), null, "stage alone never authorizes a primary workflow");
  }
});
test("leadership decisions share one reply entry without granting either submission", () => {
  for (const available of [[], ["intervention_continued"], ["intervention_abandoned"],
    ["intervention_continued", "intervention_abandoned"]]) {
    const item = { ...task, acceptanceState: "accepted", canTransferTask: false,
      workflowStage: "leader_intervention", availableProcessActions: available };
    assert.deepEqual(taskCardPrimaryActions(item), available.length ? [{ action: "intervention_reply", label: "批复意见" }] : []);
    assert.deepEqual(taskCardDrawerActions(item), []);
  }
});
test("primary actions retain assignment, capability, privacy and draft restrictions", () => {
  for (const patch of [{ acceptanceState: "unassigned" }, { personalWorkReadOnly: true }, { detailsRedacted: true },
    { canViewDetails: false }, { cardActionsSuppressed: true }, { isDeleted: true }, { quickCreate: true },
    { optimisticPending: true }, { isProjectionContext: true }, { manualArchive: true }, { timelineUnavailable: true }]) {
    assert.equal(taskCardPrimaryAction({ ...task, ...patch }), null, JSON.stringify(patch));
    assert.deepEqual(taskCardDrawerActions({ ...task, ...patch }), [], JSON.stringify(patch));
  }
  assert.equal(taskCardPrimaryAction({ ...task, independentAcceptanceSupported: false, availableProcessActions: ["accepted"] }), null);
  assert.equal(taskCardPrimaryAction({ ...task, deadlineWorkflowSupported: false, availableProcessActions: ["accepted"] }), null);
  const primaryOnly = { ...task, canEditTask: false, availableProcessActions: ["accepted"] };
  assert.equal(taskCardPrimaryAction(primaryOnly)?.action, "accepted", "independent workflow permission survives lack of task edit permission");
  assert.deepEqual(taskCardDrawerActions(primaryOnly), [], "one primary workflow does not create an empty secondary drawer");
});

test("return stays immediately left of completion confirmation and is not repeated in the drawer", () => {
  const item = { ...task, canEditTask: false, workflowStage: "pending_confirmation", acceptanceState: "accepted",
    availableProcessActions: ["archived", "returned", "progress", "intervention_requested"] };
  assert.deepEqual(taskCardPrimaryActions(item), [
    { action: "returned", label: "退回" }, { action: "archived", label: "确认完成" },
  ]);
  assert.ok(taskCardDrawerActions(item).every(item => !["returned", "archived"].includes(item.action)));
  assert.deepEqual(taskCardPrimaryActions({ ...item, availableProcessActions: ["archived"] }), [
    { action: "archived", label: "确认完成" },
  ]);
  assert.deepEqual(taskCardPrimaryActions({ ...item, availableProcessActions: ["returned"] }), []);
  assert.deepEqual(taskCardDrawerActions({ ...item, availableProcessActions: ["returned"] }), [
    { action: "returned", label: "退回" },
  ]);
});

test("terminal cards ignore stale capabilities and only retain authorized restart and independent registration", () => {
  for (const workflowStage of ["completed", "terminated"]) {
    const item = { ...task, workflowStage, workflowState: "processing" };
    assert.deepEqual(taskCardActions(item), [{ action: "restarted", label: "重启" }, { action: "task_archived", label: "归档" }]);
    assert.equal(canTransferTaskFromCard(item), false);
    assert.equal(canRegisterTaskFromCard(item), true);
    assert.deepEqual(taskCardPrimaryActions(item), [{ action: "restarted", label: "重启" }, { action: "task_archived", label: "归档" }]);
    assert.deepEqual(taskCardDrawerActions(item), []);
    assert.deepEqual(taskCardActions({ ...item, availableProcessActions: ["extension_requested", "intervention_requested"] }), []);
  }
});

test("secondary drawer orders intervention, termination, transfer then extension", () => {
  const item = { ...task, acceptanceState: "accepted", availableProcessActions: [
    "extension_requested", "completed", "intervention_requested", "aborted_by_creator",
  ] };
  assert.deepEqual(taskCardDrawerActions(item).map(item => item.action), [
    "intervention_requested", "aborted_by_creator", "transfer", "extension_requested",
  ]);
});

test("rejection stays left of termination confirmation and only authorized actions are rendered", () => {
  const item = { ...task, canEditTask: false, workflowStage: "pending_confirmation", acceptanceState: "accepted",
    availableProcessActions: ["abort_approved", "abort_rejected", "progress", "intervention_requested"] };
  assert.deepEqual(taskCardPrimaryActions(item), [
    { action: "abort_rejected", label: "拒绝" }, { action: "abort_approved", label: "确认终止" },
  ]);
  assert.deepEqual(taskCardDrawerActions(item), [{ action: "intervention_requested", label: "领导介入" }]);
  assert.deepEqual(taskCardPrimaryActions({ ...item, availableProcessActions: ["abort_approved"] }), [
    { action: "abort_approved", label: "确认终止" },
  ]);
  assert.deepEqual(taskCardPrimaryActions({ ...item, availableProcessActions: [] }), []);
});
