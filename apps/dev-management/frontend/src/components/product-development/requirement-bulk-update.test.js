import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import {
  buildRequirementBatchConfirmation,
  pruneRequirementBatchSelection,
  requirementBatchSelectionAfterSuccess,
  requirementBatchSuccessMessage,
  requirementBatchTargetsAfterSuccess,
  requirementBatchPayload,
  toggleRequirementBatchSelection,
} from "./requirement-bulk-update.js";

function cssRule(source, selector) {
  const escapedSelector = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return source.match(new RegExp(`${escapedSelector}\\s*\\{([^}]*)\\}`))?.[1] || "";
}

test("batch selection toggles IDs without duplicates and prunes hidden requirements", () => {
  let selected = toggleRequirementBatchSelection(new Set(), "2", true);
  selected = toggleRequirementBatchSelection(selected, 1, true);
  selected = toggleRequirementBatchSelection(selected, 2, true);
  assert.deepEqual([...selected], [2, 1]);
  selected = toggleRequirementBatchSelection(selected, 2, false);
  assert.deepEqual([...selected], [1]);
  assert.deepEqual([...pruneRequirementBatchSelection(new Set([1, 2, 3]), [3, 1])], [1, 3]);
});

test("batch payload supports priority, stage subsets, and atomic combined updates", () => {
  assert.deepEqual(requirementBatchPayload({
    selectedIds: new Set([3, 1, 3]),
    priority: "P0",
  }), {
    requirementIds: [3, 1],
    priority: "P0",
  });
  assert.deepEqual(requirementBatchPayload({
    selectedIds: [7, 8, 9],
    stage: "排期中",
    stageRequirementIds: [7, 9],
  }), {
    requirementIds: [7, 8, 9],
    stage: "排期中",
    stageRequirementIds: [7, 9],
  });
  assert.deepEqual(requirementBatchPayload({
    selectedIds: [4, 5],
    priority: "P1",
    stage: "已排期",
    stageRequirementIds: [],
  }), {
    requirementIds: [4, 5],
    priority: "P1",
    stage: "已排期",
    stageRequirementIds: [],
  });
  assert.throws(() => requirementBatchPayload({ selectedIds: [] }));
  assert.throws(() => requirementBatchPayload({ selectedIds: [1] }));
  assert.throws(() => requirementBatchPayload({
    selectedIds: [1],
    stage: "排期中",
    stageRequirementIds: [],
  }));
  assert.throws(() => requirementBatchPayload({
    selectedIds: [1],
    priority: "P1",
    stage: "排期中",
    stageRequirementIds: [2],
  }));
});

test("batch confirmation snapshots priority, stage, and combined operations", () => {
  const selected = new Set([3, 1]);
  const priorityConfirmation = buildRequirementBatchConfirmation({
    selectedIds: selected,
    priority: "P1",
  });
  selected.add(8);

  assert.deepEqual(priorityConfirmation, {
    payload: { requirementIds: [3, 1], priority: "P1" },
    hasPriority: true,
    hasStage: false,
    priorityRequirementIds: [3, 1],
    stageRequirementIds: [],
    skippedRequirementIds: [],
    title: "确认批量设置硬件需求优先级？",
    message: "将为 2 条硬件需求把硬件需求优先级设置为“P1”。",
    confirmText: "确认设置优先级",
  });
  assert.deepEqual(buildRequirementBatchConfirmation({
    selectedIds: [5, 6, 7],
    stage: "排期中",
    stageRequirementIds: [5, 7],
    skippedIds: [6],
  }), {
    payload: {
      requirementIds: [5, 6, 7],
      stage: "排期中",
      stageRequirementIds: [5, 7],
    },
    hasPriority: false,
    hasStage: true,
    priorityRequirementIds: [],
    stageRequirementIds: [5, 7],
    skippedRequirementIds: [6],
    title: "确认批量设置硬件需求阶段？",
    message: "将为 2 条可流转硬件需求把硬件需求阶段设置为“排期中”。另有 1 条硬件需求不符合阶段流转条件，将跳过阶段设置。阶段变更会立即更新硬件需求所在分栏及相关统计。",
    confirmText: "确认设置阶段",
  });

  assert.deepEqual(
    buildRequirementBatchConfirmation({
      selectedIds: [5, 6, 7],
      priority: "P0",
      stage: "排期中",
      stageRequirementIds: [5, 7],
      skippedIds: [6, "6"],
    }),
    {
      payload: {
        requirementIds: [5, 6, 7],
        priority: "P0",
        stage: "排期中",
        stageRequirementIds: [5, 7],
      },
      hasPriority: true,
      hasStage: true,
      priorityRequirementIds: [5, 6, 7],
      stageRequirementIds: [5, 7],
      skippedRequirementIds: [6],
      title: "确认批量设置硬件需求优先级和阶段？",
      message: "将为 3 条硬件需求把硬件需求优先级设置为“P0”，并为 2 条可流转硬件需求把硬件需求阶段设置为“排期中”。另有 1 条硬件需求不符合阶段流转条件，将跳过阶段设置。阶段变更会立即更新硬件需求所在分栏及相关统计。",
      confirmText: "确认批量设置",
    },
  );

  const noStageTargets = buildRequirementBatchConfirmation({
    selectedIds: [5, 6],
    priority: "P2",
    stage: "已排期",
    stageRequirementIds: [],
    skippedIds: [5, 6],
  });
  assert.equal(
    noStageTargets.message,
    "将为 2 条硬件需求把硬件需求优先级设置为“P2”。目标阶段“已排期”没有可流转硬件需求。另有 2 条硬件需求不符合阶段流转条件，将跳过阶段设置。",
  );
});

test("batch success clears priority selection and retains only stage-skipped requirements", () => {
  assert.deepEqual(
    [...requirementBatchSelectionAfterSuccess({ hasStage: false, skippedRequirementIds: [2] })],
    [],
  );
  assert.deepEqual(
    [...requirementBatchSelectionAfterSuccess({ hasStage: true, skippedRequirementIds: [4, "4", 8] })],
    [4, 8],
  );
});

test("batch success clears executed targets and preserves an unused priority target", () => {
  assert.deepEqual(
    requirementBatchTargetsAfterSuccess(
      { hasPriority: true, hasStage: false },
      { priority: "P1", stage: "排期中" },
    ),
    { priority: "", stage: "" },
  );
  assert.deepEqual(
    requirementBatchTargetsAfterSuccess(
      { hasPriority: false, hasStage: true },
      { priority: "P2", stage: "已排期" },
    ),
    { priority: "P2", stage: "" },
  );
  assert.deepEqual(
    requirementBatchTargetsAfterSuccess(
      { hasPriority: true, hasStage: true },
      { priority: "P0", stage: "已排期" },
    ),
    { priority: "", stage: "" },
  );
});

test("batch success feedback reports both operation counts and skipped stages", () => {
  assert.equal(requirementBatchSuccessMessage({
    hasPriority: true,
    hasStage: true,
    priorityRequirementIds: [1, 2, 3],
    stageRequirementIds: [1, 2],
    skippedRequirementIds: [3],
  }), "已为 3 条硬件需求设置硬件需求优先级，并为 2 条硬件需求设置硬件需求阶段，1 条硬件需求已跳过阶段设置");
  assert.equal(requirementBatchSuccessMessage({
    hasPriority: false,
    hasStage: true,
    priorityRequirementIds: [],
    stageRequirementIds: [1],
    skippedRequirementIds: [],
  }), "已为 1 条硬件需求设置硬件需求阶段");
});

test("requirements board exposes batch actions and both card renderers use native checkboxes", async () => {
  const [board, canvas, card, api] = await Promise.all([
    readFile(new URL("./RequirementsBoard.vue", import.meta.url), "utf8"),
    readFile(new URL("./RequirementMindMapCanvas.vue", import.meta.url), "utf8"),
    readFile(new URL("./RequirementMindMapRequirementCard.vue", import.meta.url), "utf8"),
    readFile(new URL("../../api/dev-management.js", import.meta.url), "utf8"),
  ]);

  assert.match(board, /"批量操作"/);
  assert.match(board, /批量设置硬件需求优先级/);
  assert.match(board, /批量设置硬件需求阶段/);
  assert.doesNotMatch(board, /批量设置字段/);
  assert.doesNotMatch(board, /批量设置值/);
  assert.match(board, /type="checkbox"/);
  assert.match(board, /bulkUpdateRequirements/);
  assert.match(canvas, /toggle-requirement-selection/);
  assert.match(card, /type="checkbox"/);
  assert.match(card, /:checked="selected"/);
  assert.match(api, /requirements\/bulk-update/);
});

test("batch controls expose two app selects and one shared apply action", async () => {
  const board = await readFile(new URL("./RequirementsBoard.vue", import.meta.url), "utf8");
  const toolbar = board.match(
    /<section\s+v-if="!initialLoading && requirementBatchMode"[\s\S]*?<\/section>/,
  )?.[0] || "";
  const controls = toolbar.match(/<ProductFilterSelect[\s\S]*?\/>/g) || [];

  assert.equal(controls.length, 2);
  assert.doesNotMatch(toolbar, /<select\b/);
  assert.match(controls[0], /v-model="requirementBatchPriorityValue"/);
  assert.match(controls[0], /:options="requirementBatchPriorityOptions"/);
  assert.match(controls[0], /label="硬件需求优先级"/);
  assert.match(controls[0], /:searchable="false"/);
  assert.match(controls[0], /:clearable="false"/);
  assert.match(controls[0], /teleport-menu/);
  assert.match(controls[1], /v-model="requirementBatchStageValue"/);
  assert.match(controls[1], /:options="requirementBatchStageOptions"/);
  assert.match(controls[1], /label="硬件需求阶段"/);
  assert.match(controls[1], /:searchable="false"/);
  assert.match(controls[1], /:clearable="false"/);
  assert.match(controls[1], /teleport-menu/);
  assert.match(toolbar, /data-ai-action="requirement\.bulk-update\.apply"/);
  assert.doesNotMatch(toolbar, /requirement\.bulk-update\.(?:priority|stage)\.apply/);
  assert.equal(toolbar.match(/data-ai-action=/g)?.length, 1);
  assert.match(toolbar, /v-if="canUseRequirementBatchStage"/);
  assert.match(
    toolbar,
    /class="product-requirement-batch-actions"[\s\S]*?class="product-requirement-batch-controls"[\s\S]*?toggleAllVisibleRequirementBatchItems[\s\S]*?v-model="requirementBatchPriorityValue"[\s\S]*?v-model="requirementBatchStageValue"[\s\S]*?data-ai-action="requirement\.bulk-update\.apply"/,
  );
  assert.match(board, /可设置 \$\{eligibleCount\} 条，另有 \$\{skippedCount\} 条不符合阶段流转条件/);
  assert.match(board, /if \(item\?\.stageControlled\) return false/);
  assert.match(board, /grid-template-columns:\s*max-content minmax\(180px, 280px\) minmax\(0, 1fr\) max-content/);
  assert.match(board, /grid-template-columns:\s*max-content repeat\(2, minmax\(180px, 1fr\)\) minmax\(0, 2fr\) max-content/);
  assert.match(board, /\.product-requirement-batch-field\s*\{[^}]*width:\s*100%;[^}]*min-width:\s*0;/);
  assert.match(board, /\.product-requirement-batch-apply\s*\{[^}]*width:\s*auto;[^}]*justify-self:\s*end;/);
  assert.doesNotMatch(board, /\.product-requirement-batch-apply\s*\{[^}]*min-width:\s*112px/);

});

test("the shared batch action opens one confirmation dialog before submitting", async () => {
  const board = await readFile(new URL("./RequirementsBoard.vue", import.meta.url), "utf8");
  const applyButton = board.match(
    /<button[\s\S]*?data-ai-action="requirement\.bulk-update\.apply"[\s\S]*?<\/button>/,
  )?.[0] || "";
  const confirmation = board.match(
    /<UnsavedChangesDialog\s*:open="Boolean\(requirementBatchConfirmation\)"[\s\S]*?\/>/,
  )?.[0] || "";

  assert.match(applyButton, /@click="requestRequirementBatchUpdate"/);
  assert.match(applyButton, /:disabled="requirementBatchApplyDisabled"/);
  assert.match(applyButton, /aria-haspopup="dialog"/);
  assert.doesNotMatch(applyButton, /@click="applyRequirementBatchUpdate"/);
  assert.match(confirmation, /appearance="dev-management"/);
  assert.match(confirmation, /confirm-tone="primary"/);
  assert.match(confirmation, /:busy="requirementBatchSaving"/);
  assert.match(confirmation, /:error-message="requirementBatchError"/);
  assert.match(confirmation, /@cancel="cancelRequirementBatchUpdate"/);
  assert.match(confirmation, /@confirm="applyRequirementBatchUpdate"/);
  assert.match(confirmation, /:fallback-focus-selector="requirementBatchConfirmationFocusSelector"/);
  assert.match(board, /requirement\.bulk-update\.apply/);
  assert.match(board, /bulkUpdateRequirements\(confirmation\.payload\)/);
});

test("batch card checkboxes match the existing schedule card selection style", async () => {
  const [board, card] = await Promise.all([
    readFile(new URL("./RequirementsBoard.vue", import.meta.url), "utf8"),
    readFile(new URL("./RequirementMindMapRequirementCard.vue", import.meta.url), "utf8"),
  ]);
  const laneTarget = cssRule(board, ".mini-requirement-selection");
  const laneInput = cssRule(board, ".mini-requirement-selection input");
  const mapTarget = cssRule(card, ".requirement-map-requirement-selection");
  const mapInput = cssRule(card, ".requirement-map-requirement-selection input");

  for (const target of [laneTarget, mapTarget]) {
    assert.match(target, /width:\s*30px/);
    assert.match(target, /height:\s*30px/);
    assert.match(target, /background:\s*transparent/);
    assert.doesNotMatch(target, /border(?:-radius)?:/);
  }
  for (const input of [laneInput, mapInput]) {
    assert.match(input, /width:\s*18px/);
    assert.match(input, /height:\s*18px/);
    assert.match(input, /accent-color:\s*#246bfe/);
  }
  assert.match(card, /class="requirement-map-requirement-selection nodrag nopan"/);
  assert.match(card, /:disabled="selectionDisabled"/);
  assert.match(board, /:disabled="!canSelectRequirementForBatch\(item\)"/);
});
