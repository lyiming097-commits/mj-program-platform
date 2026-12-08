import assert from "node:assert/strict";
import test from "node:test";
import {
  PROJECT_PROGRESS_FILTER_OPTIONS, PROJECT_PROGRESS_FILTERS,
  matchesProjectProgress, projectHealthLabel, projectHealthTone, projectProgressFilterValue, projectRiskLevel,
} from "./project-health.js";
import { countFacet, optionsWithCounts } from "./filter-counts.js";

test("project risk is normal through the planned node day and risk the following day", () => {
  const project = {
    due: "2026-12-31",
    stages: [{ status: "进行中", plannedDue: "2026-10-21" }],
  };
  assert.equal(projectRiskLevel(project, "2026-10-21"), "正常");
  assert.equal(projectRiskLevel(project, "2026-10-22"), "风险");
  assert.equal(projectHealthTone(project, "2026-10-22"), "warn");
});

test("completed late stages do not create project risk; missing or invalid dates are ignored", () => {
  assert.equal(projectRiskLevel({ stages: [{ status: "已完成", plannedDue: "2026-10-01" }] }, "2026-10-22"), "正常");
  assert.equal(projectRiskLevel({
    stageIndex: 1,
    stages: [
      { status: "已完成", plannedDue: "2026-10-01" },
      { status: "进行中", plannedDue: "2026-10-23" },
    ],
  }, "2026-10-22"), "正常", "completed stages before the current stage do not affect project risk");
  assert.equal(projectRiskLevel({
    status: "已完成",
    stages: [{ status: "进行中", plannedDue: "2026-10-01" }],
  }, "2026-10-22", { completedStatuses: ["已完成"] }), "正常", "completed projects only retain deadline risk");
  assert.equal(projectRiskLevel({
    stages: [{ status: "通过", plannedDue: "2026-10-01" }],
  }, "2026-10-22", {}, { completedStatus: "通过" }), "正常", "the configured completed-stage status is respected");
  for (const plannedDue of [null, "", "invalid", "2026-02-29"]) {
    assert.equal(projectRiskLevel({ stages: [{ status: "进行中", plannedDue }] }, "2026-10-22"), "正常");
  }
  assert.equal(projectRiskLevel({ stages: [{ status: "未开始", plannedDue: "2026-10-21" }] }, "2026-10-22"), "风险");
});

test("project deadline overrun takes precedence over stage risk for every project status", () => {
  for (const status of ["需求分析", "暂停", "已完成"]) {
    const project = {
      status,
      due: "2026-10-21",
      stages: [{ status: "进行中", plannedDue: "2026-10-01" }],
    };
    assert.equal(projectRiskLevel(project, "2026-10-22"), "逾期");
    assert.equal(projectHealthLabel(project, "2026-10-22", {
      pausedStatus: "暂停", completedStatuses: ["已完成"],
    }), "逾期");
    assert.equal(projectHealthTone(project, "2026-10-22"), "danger");
  }
  assert.equal(projectRiskLevel({ due: "2026-10-22" }, "2026-10-22"), "正常");
});

test("manual card risk choices override node-date risk while overdue projects keep precedence", () => {
  const lateStageProject = {
    due: "2026-12-31",
    stages: [{ status: "进行中", plannedDue: "2026-10-01" }],
  };
  assert.equal(projectRiskLevel({ ...lateStageProject, projectRiskOverride: "正常" }, "2026-10-22"), "正常");
  assert.equal(projectRiskLevel({ ...lateStageProject, extension: { projectRiskOverride: "风险" } }, "2026-10-22"), "风险");
  assert.equal(projectRiskLevel({
    ...lateStageProject,
    due: "2026-10-21",
    projectRiskOverride: "正常",
  }, "2026-10-22"), "逾期");
});

test("non-overdue paused and completed projects preserve their existing card status labels", () => {
  const workflow = { pausedStatus: "暂停", completedStatuses: ["已完成"] };
  assert.equal(projectHealthLabel({ status: "暂停" }, "2026-10-22", workflow), "暂停");
  assert.equal(projectHealthLabel({
    status: "暂停",
    stages: [{ status: "暂停", plannedDue: "2026-10-01" }],
  }, "2026-10-22", workflow), "暂停", "paused projects keep their status instead of node risk");
  assert.equal(projectHealthLabel({ status: "已完成" }, "2026-10-22", workflow), "完结");
  assert.equal(projectHealthLabel({ status: "需求分析" }, "2026-10-22", workflow), "正常");
});

test("invalid comparison dates are rejected instead of guessed", () => {
  assert.throws(() => projectRiskLevel({}, "2026-02-30"), TypeError);
});

test("desktop progress options match card health, including manual choices and lifecycle labels", () => {
  assert.deepEqual(PROJECT_PROGRESS_FILTER_OPTIONS.map(option => option.label), ["全部项目", "正常", "风险", "暂停", "已完成"]);
  const workflow = { pausedStatus: "暂停", completedStatuses: ["已完成", "正式上市"] };
  const late = { due: "2026-12-31", stages: [{ plannedDue: "2026-11-03" }] };
  const cases = [
    [{ ...late, stages: [] }, "normal"],
    [late, "risk"],
    [{ ...late, projectRiskOverride: "正常" }, "normal"],
    [{ ...late, stages: [], extension: { projectRiskOverride: "风险" } }, "risk"],
    [{ ...late, status: "暂停" }, "paused"],
    [{ ...late, status: "已完成" }, "completed"],
    [{ ...late, status: "正式上市" }, "completed"],
  ];
  for (const [project, expected] of cases) {
    assert.equal(projectProgressFilterValue(project, "2026-11-04", workflow), expected);
    for (const { value } of PROJECT_PROGRESS_FILTER_OPTIONS) {
      assert.equal(matchesProjectProgress(project, value, "2026-11-04", workflow), value === "all" || value === expected);
    }
  }
});

test("overdue projects retain progress membership and completed projects stay excluded by default", () => {
  const workflow = { pausedStatus: "搁置", completedStatuses: ["已完成", "正式上市"] };
  for (const [status, expected] of [["需求分析", "risk"], ["搁置", "paused"], ["已完成", "completed"], ["正式上市", "completed"]]) {
    for (const projectRiskOverride of [undefined, "正常", "风险"]) {
      const project = { due: "2026-11-04", status, projectRiskOverride };
      assert.notEqual(projectProgressFilterValue(project, "2026-11-04", workflow), null, "deadline day is not overdue");
      assert.equal(projectProgressFilterValue(project, "2026-11-05", workflow), expected);
      assert.equal(projectHealthLabel(project, "2026-11-05", workflow), "逾期", "card health still prioritizes overdue");
      assert.equal(matchesProjectProgress(project, ["normal", "risk", "paused"], "2026-11-05", workflow), expected !== "completed");
      for (const { value } of PROJECT_PROGRESS_FILTER_OPTIONS) {
        assert.equal(matchesProjectProgress(project, value, "2026-11-05", workflow), value === PROJECT_PROGRESS_FILTERS.ALL || value === expected);
      }
    }
  }
  for (const due of [null, "", "invalid", "2026-02-30"]) {
    assert.equal(projectProgressFilterValue({ due }, "2026-11-04", workflow), "normal");
  }
  const stage = { stages: [{ plannedDue: "2026-11-04" }] };
  assert.equal(projectProgressFilterValue(stage, "2026-11-04", workflow), "normal");
  assert.equal(projectProgressFilterValue(stage, "2026-11-05", workflow), "risk");
});

test("multi-select progress combines states and treats an empty selection as unrestricted", () => {
  const workflow = { pausedStatus: "暂停", completedStatuses: ["已完成"] };
  const projects = [
    { id: 1, status: "需求分析" },
    { id: 2, status: "需求分析", projectRiskOverride: "风险" },
    { id: 3, status: "暂停" },
    { id: 4, status: "已完成" },
    { id: 5, status: "需求分析", due: "2026-11-03" },
  ];
  const ids = (selected) => projects.filter(project => matchesProjectProgress(project, selected, "2026-11-04", workflow)).map(project => project.id);
  assert.deepEqual(ids(["normal", "risk", "paused"]), [1, 2, 3, 5]);
  assert.deepEqual(ids(["risk", "completed"]), [2, 4, 5]);
  assert.deepEqual(ids(["normal", "risk", "paused", "completed"]), [1, 2, 3, 4, 5]);
  assert.deepEqual(ids([]), [1, 2, 3, 4, 5]);
  assert.deepEqual(ids(["all"]), [1, 2, 3, 4, 5]);
});

test("progress counts classify overdue records, ignore their own selection and show zero options", () => {
  const workflow = { pausedStatus: "暂停", completedStatuses: ["已完成"] };
  const projects = [
    { type: "硬件", due: "2026-12-31" },
    { type: "硬件", projectRiskOverride: "风险" },
    { type: "硬件", due: "2026-11-03" },
    { type: "硬件", status: "暂停" },
    { type: "硬件", status: "已完成", due: "2026-11-03" },
    { type: "软件", projectRiskOverride: "风险" },
  ];
  for (const selected of [...PROJECT_PROGRESS_FILTER_OPTIONS.map(option => option.value), [], ["normal", "risk", "paused"], ["risk", "completed"]]) {
    const matches = (project, omit) => project.type === "硬件" && (omit === "progress"
      || matchesProjectProgress(project, selected, "2026-11-04", workflow));
    const counts = countFacet(projects, matches,
      project => projectProgressFilterValue(project, "2026-11-04", workflow), "progress");
    assert.deepEqual(optionsWithCounts(PROJECT_PROGRESS_FILTER_OPTIONS, counts, "all").map(option => option.count), [5, 1, 2, 1, 1]);
  }
});
