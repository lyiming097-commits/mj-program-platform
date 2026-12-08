import assert from "node:assert/strict";
import { test } from "node:test";
import { approvalViewNodes, resolveApprovalNodeView } from "./approvalNodeView.js";

const claim = {
  canManageWorkflow: true, currentNodeId: "finance", status: "finance",
  timeline: [
    { id: "apply", type: "start" }, { id: "department", type: "approval" },
    { id: "finance", type: "approval" }, { id: "finance-review", type: "approval" },
    { id: "payment", type: "approval" }, { id: "cc", type: "cc" }, { id: "end", type: "end" },
  ],
};

test("only server-authorized administrators can select the claim's approval nodes", () => {
  assert.deepEqual(approvalViewNodes(claim).map(node => node.id), ["department", "finance", "finance-review", "payment"]);
  for (const input of [null, { ...claim, canManageWorkflow: false }, { ...claim, canManageWorkflow: "true" }]) {
    assert.deepEqual(approvalViewNodes(input), []);
    assert.equal(resolveApprovalNodeView(input, "finance-review").node, null);
    assert.equal(resolveApprovalNodeView(input, "finance-review").financeGrouped, Boolean(input));
  }
  assert.equal(resolveApprovalNodeView(claim, "missing").node, null);
  assert.equal(resolveApprovalNodeView(claim, "apply").node, null);
});

test("switching past and future views preserves the actual node, state and source data", () => {
  const before = structuredClone(claim);
  const review = resolveApprovalNodeView(claim, "finance-review");
  assert.equal(review.financeGrouped, true);
  assert.equal(review.preview, true);
  assert.equal(review.node, claim.timeline[3]);
  assert.equal(resolveApprovalNodeView(claim, "department").financeGrouped, false);
  assert.equal(resolveApprovalNodeView(claim, "payment").preview, true);
  assert.equal(resolveApprovalNodeView(claim, "finance").preview, false);
  assert.equal(resolveApprovalNodeView(claim, "").financeGrouped, true);
  for (const node of ["finance", "finance-review", "payment"]) assert.equal(resolveApprovalNodeView(claim,node).financeGrouped,true);
  assert.deepEqual(claim, before);
});

test("completed and returned claims can preview recheck without becoming actionable; revoked access falls back to the real node", () => {
  for (const status of ["paid", "completed", "returned"]) {
    const state = resolveApprovalNodeView({ ...claim, status, currentNodeId: "finance-review" }, "finance-review");
    assert.equal(state.preview, true);
    assert.equal(state.financeGrouped, true);
    assert.equal(state.editable, false);
  }
  assert.equal(resolveApprovalNodeView({ ...claim, canManageWorkflow: false }, "finance-review").node, null);
  assert.equal(resolveApprovalNodeView({ ...claim, currentNodeId: "finance-review" }, "").financeGrouped, true);
});

test("administrators edit across views only with the explicit server content capability", () => {
  for (const node of ["department", "finance", "finance-review", "payment"]) {
    const editable = { ...claim, canAmend: true, canApprove: false, alreadyHandledByMe: true };
    assert.equal(resolveApprovalNodeView(editable, node).editable, true);
    assert.equal(resolveApprovalNodeView({ ...editable, canAmend: false }, node).editable, false);
  }
  assert.equal(resolveApprovalNodeView({ ...claim, canApprove: true }, "finance-review").editable, false);
  assert.equal(resolveApprovalNodeView({ ...claim, canManageWorkflow: false, canAmend: false, canApprove: true }, "finance-review").editable, false);
  assert.equal(resolveApprovalNodeView({ ...claim, canManageWorkflow: false, canAmend: true }, "finance-review").node, null);
  for (const status of ["paid", "completed", "returned", "draft"]) {
    assert.equal(resolveApprovalNodeView({ ...claim, status, canAmend: true }, "finance-review").editable, false);
  }
});
