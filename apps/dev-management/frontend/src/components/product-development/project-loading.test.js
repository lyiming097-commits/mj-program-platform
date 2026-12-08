import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { projectCardSummary, isProjectSummary } from "./project-loading.js";
import { PROJECT_PROGRESS_FILTER_OPTIONS, matchesProjectProgress } from "./project-health.js";
import {
  buildProjectListTypes, currentProjectStageName,
  matchesProjectLifecyclePeriod,
} from "../../data/project-filters.js";

test("summary projection preserves search, filter, statistics and month inputs while isolating the detail graph", () => {
  const full = {
    id: 1, name: "控制器项目", projectNo: "P-001", type: "硬件", customer: "客户甲", owner: "张三",
    priority: "P1", risk: "风险", status: "设计", currentStageId: 12, stageIndex: 1,
    start: "2026-10-01", due: "2026-12-31", requirementIds: [21, 22], softwareDefectIds: [31],
    productSource: "custom", customTreeId: 8, customProductId: 9, productPath: [{ name: "硬件树" }, { name: "控制器" }],
    stages: [{ id: 11, name: "规划", sequenceNo: 1, lifecyclePeriod: "early" }, {
      id: 12, name: "设计", sequenceNo: 2, lifecyclePeriod: "middle",
      plannedDue: "2026-10-20", actualEnd: "2026-10-19", tasks: [{ id: 5 }], outputs: [{ id: 6 }],
    }],
    tasks: [{ id: 5 }], requirements: [{ id: 21 }], softwareDefects: [{ id: 31 }], progressLogs: [{ id: 7 }],
    weeklyReport: { status: 'overdue', required: true, canEdit: true, receivedAt: 100 },
  };
  const card = projectCardSummary(full);
  assert.deepEqual(card.weeklyReport, full.weeklyReport);
  assert.notEqual(card.weeklyReport, full.weeklyReport);
  assert.ok(isProjectSummary(card));
  assert.equal(isProjectSummary(full), false);
  assert.ok(isProjectSummary({ _scheduleSummary: true }));
  const workflow = { pausedStatus: "暂停", completedStatuses: ["已完成"] };
  for (const { value } of PROJECT_PROGRESS_FILTER_OPTIONS) {
    assert.equal(matchesProjectProgress(card, value, "2026-10-22", workflow), matchesProjectProgress(full, value, "2026-10-22", workflow));
  }
  for (const period of ["", "early", "middle", "late"]) {
    assert.equal(matchesProjectLifecyclePeriod(card, period), matchesProjectLifecyclePeriod(full, period));
  }
  assert.deepEqual(buildProjectListTypes(["硬件", "软件"], [card]), buildProjectListTypes(["硬件", "软件"], [full]));
  assert.equal(currentProjectStageName(card), currentProjectStageName(full));
  for (const key of ["name", "projectNo", "customer", "owner", "type", "priority", "status", "start", "due", "productPath", "requirementIds", "softwareDefectIds"]) {
    assert.deepEqual(card[key], full[key]);
  }
  card.stages[1].plannedDue = "2026-11-01";
  card.requirementIds.push(99);
  assert.equal(full.stages[1].plannedDue, "2026-10-20");
  assert.deepEqual(full.requirementIds, [21, 22]);
  for (const key of ["tasks", "requirements", "softwareDefects", "progressLogs", "extension"]) assert.equal(key in card, false);
  assert.equal("outputs" in card.stages[1], false);
});

test("list and detail resources remain separate and full templates load only in the create dialog", () => {
  const board = readFileSync(new URL("./ProjectsBoard.vue", import.meta.url), "utf8");
  const references = readFileSync(new URL("../../data/useDevManagementReferenceData.js", import.meta.url), "utf8");
  const dialog = readFileSync(new URL("./ProjectCreateDialog.vue", import.meta.url), "utf8");
  assert.doesNotMatch(board, /listProjects\(|loadProjectTemplates\(|useActivePageRefresh/);
  assert.match(board, /projectDetailRecord = ref\(null\)/);
  assert.match(board, /writeRevision === projectWriteRevision/);
  assert.match(board, /projectDetailRequests\.has\(key\)/);
  assert.match(board, /state\.value\.projects = projects\.map\(projectCardSummary\)/);
  assert.match(board, /void loadDetailDirectories\(\)/);
  assert.match(board, /project\.list\.retry/);
  assert.match(board, /project\.metadata\.retry/);
  assert.match(board, /project\.templates\.retry/);
  const summaryLoad = references.match(/async function loadProjectTemplateSummaries[\s\S]*?\n}/)[0];
  assert.doesNotMatch(summaryLoad, /applyTemplates|projectTemplates\[/);
  assert.match(dialog, /watch\(\(\) => props\.open,[\s\S]*loadProjectTemplates\(\)/);
});
