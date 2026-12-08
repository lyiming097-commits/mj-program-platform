import assert from "node:assert/strict";
import test from "node:test";

import {
  lifecyclePeriodForSequence,
  moveTemplateStage,
  normalizeTemplateStageOrder,
  orderedTemplateTypes,
  reorderTemplateLine,
  TEMPLATE_MATRIX_METRICS,
  templatePeriodColumnWidths,
  templateTypeLabel,
} from "./project-template-matrix.js";

function stage(stageKey, lifecyclePeriod, sequenceNo) {
  return { stageKey, lifecyclePeriod, sequenceNo };
}

test("legacy template stages map into five lifecycle periods", () => {
  assert.deepEqual(
    [1, 2, 3, 4, 5, 6].map(lifecyclePeriodForSequence),
    ["early", "early_middle", "middle", "middle_late", "late", "late"],
  );
});

test("template rows keep the four core work types first and append extensions", () => {
  const templates = {
    定制开发: {},
    软件新开发: {},
    硬件优化修复: {},
    平台开发: {},
    软件优化修复: {},
    硬件新开发: {},
  };
  assert.deepEqual(orderedTemplateTypes(templates), [
    "硬件优化修复",
    "硬件新开发",
    "软件优化修复",
    "软件新开发",
    "定制开发",
    "平台开发",
  ]);
  assert.equal(templateTypeLabel("硬件优化修复"), "硬件优化修复");
  assert.equal(templateTypeLabel("定制开发"), "定制开发");
});

test("renamed base templates keep their position through the stable template key", () => {
  const templates = {
    定制开发: { key: "custom-template" },
    硬件维护模板: { key: "base-hardware-improvement-v1" },
    硬件新开发: { key: "base-hardware-new-v1" },
    软件优化修复: { key: "base-software-improvement-v1" },
    软件新开发: { key: "base-software-new-v1" },
  };
  assert.deepEqual(orderedTemplateTypes(templates), [
    "硬件维护模板",
    "硬件新开发",
    "软件优化修复",
    "软件新开发",
    "定制开发",
  ]);
});

test("matrix metrics expose one shared node-card height baseline", () => {
  assert.equal(TEMPLATE_MATRIX_METRICS.workTypeWidth, 210);
  assert.equal(TEMPLATE_MATRIX_METRICS.nodeCardMinHeight, 104);
  assert.equal(TEMPLATE_MATRIX_METRICS.periodCellPadding, 10);
});

test("moving a node changes only its period and produces consecutive global order", () => {
  const original = [
    stage("one", "early", 1),
    stage("two", "early_middle", 2),
    stage("three", "middle", 3),
    stage("four", "middle", 4),
    stage("five", "late", 5),
  ];
  const moved = moveTemplateStage(original, "five", "middle", "three", "after");
  assert.deepEqual(moved.map((item) => item.stageKey), ["one", "two", "three", "five", "four"]);
  assert.deepEqual(moved.map((item) => item.sequenceNo), [1, 2, 3, 4, 5]);
  assert.equal(moved[3].lifecyclePeriod, "middle");
  assert.equal(original[4].lifecyclePeriod, "late");
});

test("moving to an empty period inserts the node in lifecycle order", () => {
  const moved = moveTemplateStage([
    stage("one", "early", 1),
    stage("two", "middle", 2),
    stage("three", "late", 3),
  ], "three", "early_middle");
  assert.deepEqual(moved.map((item) => item.stageKey), ["one", "three", "two"]);
  assert.deepEqual(moved.map((item) => item.lifecyclePeriod), ["early", "early_middle", "middle"]);
});

test("normalization preserves order inside each period and repairs missing periods", () => {
  const normalized = normalizeTemplateStageOrder([
    stage("late", "late", 3),
    stage("early-two", "early", 2),
    stage("early-one", "unknown", 1),
  ]);
  assert.deepEqual(normalized.map((item) => item.stageKey), ["early-one", "early-two", "late"]);
  assert.deepEqual(normalized.map((item) => item.sequenceNo), [1, 2, 3]);
});

test("template task and output lines reorder around a target without mutating the draft", () => {
  const original = [
    { _uiKey: "one", name: "任务一" },
    { _uiKey: "two", name: "任务二" },
    { _uiKey: "three", name: "任务三" },
  ];
  const movedBefore = reorderTemplateLine(original, "three", "one", "before");
  const movedAfter = reorderTemplateLine(original, "one", "three", "after");

  assert.deepEqual(movedBefore.map((item) => item._uiKey), ["three", "one", "two"]);
  assert.deepEqual(movedAfter.map((item) => item._uiKey), ["two", "three", "one"]);
  assert.deepEqual(reorderTemplateLine(original, "one", "one", "before"), original);
  assert.deepEqual(reorderTemplateLine(original, "missing", "one", "before"), original);
  assert.deepEqual(original.map((item) => item._uiKey), ["one", "two", "three"]);
});

test("period columns expand to the maximum horizontal node count across template rows", () => {
  const widths = templatePeriodColumnWidths({
    hardware: {
      stages: [
        stage("one", "early", 1),
        stage("two", "early", 2),
        stage("three", "middle", 3),
      ],
    },
    software: {
      stages: [
        stage("four", "early", 1),
        stage("five", "early", 2),
        stage("six", "early", 3),
      ],
    },
  }, ["hardware", "software"]);

  assert.equal(
    widths.early,
    (3 * TEMPLATE_MATRIX_METRICS.nodeCardWidth)
      + (2 * TEMPLATE_MATRIX_METRICS.nodeGap)
      + TEMPLATE_MATRIX_METRICS.periodInlinePadding,
  );
  assert.equal(widths.middle, TEMPLATE_MATRIX_METRICS.periodMinWidth);
  assert.equal(widths.late, TEMPLATE_MATRIX_METRICS.periodMinWidth);
});
