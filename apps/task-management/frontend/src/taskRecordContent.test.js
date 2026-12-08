import assert from "node:assert/strict";
import test from "node:test";
import { formatRecordTime, isHumanProcessRecord, taskHistoryStage } from "./taskRecordContent.js";
import { normalizeTaskProcessRecord, TASK_WORKFLOW_ACTIONS } from "./taskWorkflow.js";

test("processing records include written workflow notes and images, not empty or automatic events", () => {
  for (const action of Object.keys(TASK_WORKFLOW_ACTIONS)) {
    assert.equal(isHumanProcessRecord({ action, contentText: "说明" }), true);
    assert.equal(isHumanProcessRecord({ action, contentText: "\n\u200b\u00a0\ufeff" }), false);
  }
  assert.equal(isHumanProcessRecord({ action: "progress", contentText: "[图片]" }), true);
  assert.equal(isHumanProcessRecord({ action: "created", contentText: "创建说明" }), false);
  assert.equal(isHumanProcessRecord({ action: "transferred", contentText: "转交给其他人" }), false);
});

test("record times use Shanghai and preserve seconds", () => {
  assert.equal(formatRecordTime("2026-11-20T01:02:03Z"), "2026-11-20 09:02:03");
  assert.equal(formatRecordTime(""), "—");
  assert.equal(formatRecordTime("bad"), "—");
});

test("history stages use the recorded outcome and accept legacy Chinese snapshots without inventing missing stages", () => {
  assert.equal(taskHistoryStage({ processRecord: { toState: "completed" }, details: { before: { workflowState: "进行中" } } }).value, "completed");
  assert.equal(taskHistoryStage({ changes: [{ field: "workflowState", before: "已完成", after: "进行中" }] }).value, "processing");
  assert.equal(taskHistoryStage({ details: { after: { workflowState: "待开始" } } }).value, "not_started");
  assert.equal(taskHistoryStage({ details: { after: { workflow_stage: "completion_pending" } } }).value, "pending_confirmation");
  assert.equal(taskHistoryStage({ action: "copied", details: { workflowStage: "terminated" } }).value, "terminated");
  assert.equal(taskHistoryStage({ details: { workflowState: "待接收", before: { workflowState: "进行中" } } }).value, "pending_acceptance");
  assert.equal(taskHistoryStage({ details: { before: { workflowState: "已终止" } } }).value, "terminated");
  assert.equal(taskHistoryStage({ action: "updated", details: {} }).value, "unknown");
  assert.equal(taskHistoryStage({ processRecord: normalizeTaskProcessRecord({ id: "old-record" }) }).value, "unknown");
  assert.equal(taskHistoryStage({ processRecord: normalizeTaskProcessRecord({ toState: "not_started", toStage: "processing" }) }).value, "not_started");
});
