import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  latestProjectProgressStage,
  projectProgressCenterPlan,
} from "./project-progress-scroll.js";

const component = readFileSync(new URL("./ProjectsBoard.vue", import.meta.url), "utf8");

test("latestProjectProgressStage selects the last stage occurrence", () => {
  const firstStage = { id: "stage-1-1", recordType: "stage", title: "需求确认" };
  const repeatedStage = { id: "stage-1-2", recordType: "stage", title: "需求确认" };
  const records = [
    firstStage,
    { id: "transition-1", recordType: "transition" },
    { id: "log-1", recordType: "log" },
    repeatedStage,
    { id: "completion-1", recordType: "completion" },
  ];

  assert.equal(latestProjectProgressStage(records), repeatedStage);
  assert.equal(latestProjectProgressStage([{ recordType: "log" }]), null);
  assert.equal(latestProjectProgressStage([]), null);
});

test("projectProgressCenterPlan centers a target already inside the scroll range", () => {
  assert.deepEqual(projectProgressCenterPlan({
    containerTop: 100,
    scrollTop: 200,
    clientHeight: 600,
    scrollHeight: 1200,
    targetTop: 350,
    targetHeight: 100,
  }), {
    paddingBefore: 0,
    paddingAfter: 0,
    scrollTop: 200,
  });
});

test("projectProgressCenterPlan adds only the missing edge space", () => {
  assert.deepEqual(projectProgressCenterPlan({
    clientHeight: 600,
    scrollHeight: 1200,
    targetTop: 1000,
    targetHeight: 100,
  }), {
    paddingBefore: 0,
    paddingAfter: 150,
    scrollTop: 750,
  });
  assert.deepEqual(projectProgressCenterPlan({
    clientHeight: 600,
    scrollHeight: 600,
    targetTop: 100,
    targetHeight: 100,
  }), {
    paddingBefore: 150,
    paddingAfter: 0,
    scrollTop: 0,
  });
});

test("projectProgressCenterPlan ignores retained positioning space when recalculating", () => {
  assert.deepEqual(projectProgressCenterPlan({
    clientHeight: 600,
    scrollHeight: 1350,
    targetTop: 1000,
    targetHeight: 100,
    currentPaddingAfter: 150,
  }), {
    paddingBefore: 0,
    paddingAfter: 150,
    scrollTop: 750,
  });
  assert.deepEqual(projectProgressCenterPlan({
    clientHeight: 600,
    scrollHeight: 750,
    targetTop: 250,
    targetHeight: 100,
    currentPaddingBefore: 150,
  }), {
    paddingBefore: 150,
    paddingAfter: 0,
    scrollTop: 0,
  });
});

test("projectProgressCenterPlan top-aligns an oversized target", () => {
  assert.deepEqual(projectProgressCenterPlan({
    clientHeight: 300,
    scrollHeight: 900,
    targetTop: 500,
    targetHeight: 420,
    oversizedTargetInset: 12,
  }), {
    paddingBefore: 0,
    paddingAfter: 0,
    scrollTop: 488,
  });
});

test("projectProgressCenterPlan returns a stable reset for unmeasurable layouts", () => {
  assert.deepEqual(projectProgressCenterPlan({ clientHeight: 0, targetHeight: 100 }), {
    paddingBefore: 0,
    paddingAfter: 0,
    scrollTop: 0,
  });
});

test("project progress tab integrates cancellable centered scrolling", () => {
  assert.match(component, /ref="projectDetailScrollRef" class="pd-project-detail-scroll"/);
  assert.match(component, /const container = progressScrollRef\.value/);
  assert.match(component, /ref="progressTimelineRef" class="pd-progress-timeline" :style="progressTimelineStyle"/);
  assert.match(component, /:data-progress-latest-stage="record\.id === latestProjectProgressStageId \? 'true' : undefined"/);
  assert.match(component, /@click="selectProjectDetailTab\('progress'\)"/);
  assert.match(component, /querySelector\('\[data-progress-latest-stage="true"\] \.pd-progress-stage-card'\)/);
  assert.match(component, /projectProgressScrollRequestIsCurrent\(requestId, projectId\)/);
  assert.match(component, /window\.matchMedia\?\.\("\(prefers-reduced-motion: reduce\)"\)\?\.matches/);
  assert.match(component, /behavior: reduceMotion \? "auto" : "smooth"/);
  assert.match(component, /padding: calc\(2px \+ var\(--pd-progress-center-padding-before, 0px\)\)[^;]*calc\(8px \+ var\(--pd-progress-center-padding-after, 0px\)\)/);
});

test("only visible user-driven progress updates request recentering", () => {
  assert.match(component, /function centerLatestProjectProgressStageIfVisible\(\)/);
  assert.match(component, /project\.progressLogs = [^;]+;\s*closeProgressLog\(\);\s*centerLatestProjectProgressStageIfVisible\(\);/);
  assert.match(component, /replaceProject\(await advanceProjectApi\(project\.id\)\);\s*centerLatestProjectProgressStageIfVisible\(\);/);
  assert.match(component, /replaceProject\(await rollbackProjectApi\([\s\S]*?\)\);[\s\S]*?centerLatestProjectProgressStageIfVisible\(\);/);
  assert.doesNotMatch(component, /watch\(projectProgressRecords/);
});
