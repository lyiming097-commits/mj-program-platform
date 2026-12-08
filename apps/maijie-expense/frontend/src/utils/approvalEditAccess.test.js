import test from "node:test";
import assert from "node:assert/strict";
import { canEditApprovalContent } from "./approvalEditAccess.js";

test("ordinary submitted users stay locked and older APIs cannot infer admin editing", () => {
  const pending = { status: "finance", canApprove: true };
  assert.equal(canEditApprovalContent({ ...pending, canAmend: false }), false);
  assert.equal(canEditApprovalContent({ ...pending, canAmend: false, alreadyHandledByMe: true }), false);
  assert.equal(canEditApprovalContent({ ...pending, canWithdraw: true, withdrawTargets: [{ key: "applicant" }] }), false);
  assert.equal(canEditApprovalContent({ ...pending, withdrawTargets: [{ key: "approval:1" }] }), false);
});

test("pending or recalled reviewers may edit only when the current capability permits it", () => {
  assert.equal(canEditApprovalContent({ status: "finance", canApprove: true, canAmend: true, canWithdraw: true }), true);
  assert.equal(canEditApprovalContent({ status: "approving", canApprove: true, canAmend: true }), true);
  assert.equal(canEditApprovalContent({ status: "payment", canApprove: true }), true);
  assert.equal(canEditApprovalContent({ status: "finance", canApprove: false, canAmend: true }), true);
  for (const status of ["draft", "returned", "paid", "completed"]) {
    assert.equal(canEditApprovalContent({ status, canApprove: true, canAmend: true }), false);
  }
});

test("administrator content capability is independent of signing and previous handling", () => {
  for (const status of ["approving", "finance", "payment"]) {
    assert.equal(canEditApprovalContent({ status, canApprove: false, canAmend: true, alreadyHandledByMe: true, canWithdraw: true }), true);
    assert.equal(canEditApprovalContent({ status, canApprove: true, canAmend: false }), false);
  }
  assert.equal(canEditApprovalContent(null), false);
});
