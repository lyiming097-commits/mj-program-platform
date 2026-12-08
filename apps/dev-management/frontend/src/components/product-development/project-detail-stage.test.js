import assert from "node:assert/strict";
import test from "node:test";

import { projectStageExecutionStatus } from "./project-detail-stage.js";

const projectWorkflow = { pausedStatus: "暂停", completedStatuses: ["已完成"] };
const stageWorkflow = { pendingStatus: "未开始", activeStatus: "进行中", completedStatus: "已完成" };
const status = (project, index) => projectStageExecutionStatus(project, index, projectWorkflow, stageWorkflow);

test("node execution labels ignore pending or failed gate review states", () => {
  const project = {
    currentStageId: 12, stageIndex: 1, status: "开发中", gates: ["通过", "未开始", "进行中"],
    stages: [
      { id: 11, status: "已完成", gateStatus: "通过" },
      { id: 12, status: "进行中", gateStatus: "未开始" },
      { id: 13, status: "未开始", gateStatus: "进行中" },
    ],
  };
  const before = structuredClone(project);
  assert.deepEqual(project.stages.map((_, index) => status(project, index)), ["已完成", "进行中", "未开始"]);
  project.stages[1].gateStatus = "不通过";
  assert.equal(status(project, 1), "进行中");
  project.stages[1].gateStatus = "未开始";
  assert.deepEqual(project, before);
});

test("pausing only changes the current node label and resuming restores its execution status", () => {
  const project = {
    status: "暂停", currentStageId: "12", stageIndex: 0,
    stages: [{ id: 11, status: "已完成" }, { id: 12, status: "进行中" }, { id: 13, status: "未开始" }],
  };
  assert.deepEqual(project.stages.map((_, index) => status(project, index)), ["已完成", "暂停", "未开始"]);
  project.status = "开发中";
  assert.equal(status(project, 1), "进行中");
  project.stages[1].status = "暂停";
  assert.equal(status(project, 1), "暂停");
});

test("missing execution statuses fall back to the current node and workflow, never the gate", () => {
  const project = {
    currentStageId: 12, stageIndex: 0, gates: ["未开始", "未开始", "通过"],
    stages: [{ id: 11 }, { id: 12 }, { id: 13 }],
  };
  assert.deepEqual(project.stages.map((_, index) => status(project, index)), ["已完成", "进行中", "未开始"]);
  assert.equal(status({ ...project, status: "已完成" }, 2), "已完成");
  assert.equal(status({ ...project, currentStageId: null, stageIndex: 2 }, 2), "进行中");
});

test("workflow labels remain configurable without overwriting explicit execution data", () => {
  const project = { status: "On hold", currentStageId: 1, stages: [{ id: 1 }, { id: 2, status: "Custom" }] };
  const flow = { pausedStatus: "On hold", completedStatuses: ["Done"] };
  const stages = { pendingStatus: "Pending", activeStatus: "Active", completedStatus: "Done" };
  assert.equal(projectStageExecutionStatus(project, 0, flow, stages), "On hold");
  assert.equal(projectStageExecutionStatus(project, 1, flow, stages), "Custom");
  assert.equal(projectStageExecutionStatus({ ...project, status: "Active" }, 0, flow, stages), "Active");
});
