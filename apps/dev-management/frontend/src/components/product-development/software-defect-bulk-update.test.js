import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import {
  buildRequirementBatchConfirmation,
  requirementBatchSuccessMessage,
  SOFTWARE_REQUIREMENT_BATCH_CONFIG,
} from "./requirement-bulk-update.js";

function cssRule(source, selector) {
  const escapedSelector = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return source.match(new RegExp(`${escapedSelector}\\s*\\{([^}]*)\\}`))?.[1] || "";
}

test("software requirement batch helper uses isolated payload fields and terminology", () => {
  const confirmation = buildRequirementBatchConfirmation({
    selectedIds: [3, 1, 2],
    priority: "P0",
    stage: "排期中",
    stageRequirementIds: [3, 1],
    skippedIds: [2],
    config: SOFTWARE_REQUIREMENT_BATCH_CONFIG,
  });

  assert.deepEqual(confirmation.payload, {
    softwareDefectIds: [3, 1, 2],
    priority: "P0",
    stage: "排期中",
    stageSoftwareDefectIds: [3, 1],
  });
  assert.equal(confirmation.title, "确认批量设置软件需求优先级和阶段？");
  assert.equal(
    confirmation.message,
    "将为 3 条软件需求把软件需求优先级设置为“P0”，并为 2 条可流转软件需求把软件需求阶段设置为“排期中”。另有 1 条软件需求不符合阶段流转条件，将跳过阶段设置。阶段变更会立即更新软件需求所在分栏及相关统计。",
  );
  assert.equal(
    requirementBatchSuccessMessage(confirmation, SOFTWARE_REQUIREMENT_BATCH_CONFIG),
    "已为 3 条软件需求设置软件需求优先级，并为 2 条软件需求设置软件需求阶段，1 条软件需求已跳过阶段设置",
  );
  assert.doesNotMatch(JSON.stringify(confirmation.payload), /requirementIds|stageRequirementIds/);
  assert.doesNotMatch(`${confirmation.title}${confirmation.message}`, /硬件需求/);
});

test("software requirements board exposes one confirmed batch operation", async () => {
  const [board, api, toolbar] = await Promise.all([
    readFile(new URL("./SoftwareDefectsBoard.vue", import.meta.url), "utf8"),
    readFile(new URL("../../api/dev-management.js", import.meta.url), "utf8"),
    readFile(new URL("./SoftwareDefectBatchToolbar.vue", import.meta.url), "utf8"),
  ]);
  const controls = toolbar.match(/<ProductFilterSelect[\s\S]*?\/>/g) || [];
  const confirmation = board.match(
    /<UnsavedChangesDialog\s+:open="Boolean\(requirementBatchConfirmation\)"[\s\S]*?\/>/,
  )?.[0] || "";

  assert.match(board, /{{ requirementBatchMode \? "退出批量操作" : "批量操作" }}/);
  assert.equal(controls.length, 2);
  assert.match(controls[0], /label="软件需求优先级"/);
  assert.match(controls[1], /label="软件需求阶段"/);
  assert.match(board, /@toggle-all="toggleAllVisibleRequirementBatchItems"/);
  assert.match(toolbar, /data-ai-action="software-defect\.bulk-update\.apply"/);
  assert.match(toolbar, /stageMessage/);
  assert.doesNotMatch(toolbar, /<select\b/);
  assert.match(board, /bulkUpdateSoftwareDefects\(confirmation\.payload\)/);
  assert.match(board, /if \(item\?\.stageControlled\) return false/);
  assert.match(confirmation, /appearance="dev-management"/);
  assert.match(confirmation, /:busy="requirementBatchSaving"/);
  assert.match(confirmation, /:error-message="requirementBatchError"/);
  assert.match(confirmation, /@cancel="cancelRequirementBatchUpdate"/);
  assert.match(confirmation, /@confirm="applyRequirementBatchUpdate"/);
  assert.match(api, /software-defects\/bulk-update/);
});

test("software requirement lane and mind-map cards share native selection controls", async () => {
  const [board, workspace, canvas, card] = await Promise.all([
    readFile(new URL("./SoftwareDefectsBoard.vue", import.meta.url), "utf8"),
    readFile(new URL("./SoftwareDefectCustomTreesWorkspace.vue", import.meta.url), "utf8"),
    readFile(new URL("./SoftwareDefectMindMapCanvas.vue", import.meta.url), "utf8"),
    readFile(new URL("./SoftwareDefectMindMapCard.vue", import.meta.url), "utf8"),
  ]);
  const laneTarget = cssRule(board, ".mini-requirement-selection");
  const laneInput = cssRule(board, ".mini-requirement-selection input");
  const mapTarget = cssRule(card, ".requirement-map-requirement-selection");
  const mapInput = cssRule(card, ".requirement-map-requirement-selection input");

  for (const target of [laneTarget, mapTarget]) {
    assert.match(target, /width:\s*30px/);
    assert.match(target, /height:\s*30px/);
    assert.match(target, /background:\s*transparent/);
  }
  for (const input of [laneInput, mapInput]) {
    assert.match(input, /width:\s*18px/);
    assert.match(input, /height:\s*18px/);
    assert.match(input, /accent-color:\s*#246bfe/);
  }
  assert.match(board, /:disabled="!canSelectRequirementForBatch\(item\)"/);
  assert.match(workspace, /selected-software-defect-ids/);
  assert.match(workspace, /toggle-software-defect-selection/);
  assert.match(canvas, /selectedSoftwareDefectIdSet/);
  assert.match(canvas, /toggle-software-defect-selection/);
  assert.match(card, /class="requirement-map-requirement-selection nodrag nopan"/);
  assert.match(card, /:disabled="selectionDisabled"/);
  assert.match(card, /if \(props\.batchMode\)/);
});
